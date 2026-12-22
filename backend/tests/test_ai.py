"""可选 AI：用一个假的 OpenAI 兼容服务验证转发、取材和权限。"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import ai
from app.automations import chat_message
from app.db import write_session
from app.models import PageText
from app.util import new_id
from tests.conftest import TestClient, User, app

seen: list[dict] = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *_): ...

    def _send(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        self._send(200, json.dumps({"data": [{"id": "small"}, {"id": "big"}]}))

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["content-length"]))
        if self.path.endswith("/audio/transcriptions"):
            seen.append({"raw": raw})
            if b"verbose_json" in raw and b"plain-model" in raw:
                return self._send(400, json.dumps({"error": {"message": "unsupported format"}}))
            segs = [{"start": 0, "end": 2, "text": "大家好。"}, {"start": 2.1, "end": 4, "text": "开始吧。"}, {"start": 65, "end": 67, "text": "下一项"}]
            return self._send(200, json.dumps({"text": "整段文字", **({"segments": segs} if b"verbose_json" in raw else {})}))
        if self.path.endswith("/hook"):
            seen.append(json.loads(raw))
            return self._send(400 if "bad" in self.path else 200, "no_text")
        body = json.loads(raw)
        seen.append({**body, "auth": self.headers.get("authorization")})
        if body["model"] == "missing":
            return self._send(404, json.dumps({"error": {"message": "model not found"}}))
        out = "".join(f"data: {json.dumps({'choices': [{'delta': {'content': x}}]}, ensure_ascii=False)}\n\n" for x in ("<thi", "nk>先想想", "</think>\n\n你", "好", " [1]"))
        self._send(200, out + "data: [DONE]\n\n", "text/event-stream")


@pytest.fixture
def model(owner):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    owner.req("PATCH", "/admin/settings", json={"ai_url": f"http://127.0.0.1:{srv.server_port}/v1", "ai_model": "small", "ai_key": "sk-local", "ai_prompt": "称呼用您"})
    seen.clear()
    yield
    owner.req("PATCH", "/admin/settings", json={"ai_url": "", "ai_model": "", "ai_key": "", "ai_prompt": ""})
    srv.shutdown()


def events(r):
    assert r.status_code == 200, r.text
    return [json.loads(x[6:]) for x in r.text.split("\n\n") if x]


def test_off_by_default(owner):
    assert owner.get("/boot")["ai"] is False
    assert owner.req("POST", "/ai/write", 403, json={"task": "fix", "text": "x"})["code"] == "ai_off"


def test_write(owner, model):
    assert owner.get("/boot")["ai"] is True
    ev = events(owner.http.post("/api/ai/write", json={"task": "translate", "arg": "日本語", "text": "原文"}))
    assert "".join(x["t"] for x in ev) == "你好 [1]"  # 思考过程不外露
    sent = seen[-1]
    assert sent["auth"] == "Bearer sk-local" and "称呼用您" in sent["messages"][0]["content"] and "日本語" in sent["messages"][1]["content"]
    events(owner.http.post("/api/ai/write", json={"task": "improve", "text": "原文", "draft": "初稿", "arg": "再短点"}))
    assert [m["content"] for m in seen[-1]["messages"][2:]] == ["初稿", "再短点"]


def test_errors_and_key(owner, member, model):
    assert owner.get("/admin/settings")["values"]["ai_key"] == "••••••••"
    owner.req("PATCH", "/admin/settings", json={"ai_key": "••••••••", "ai_model": "missing"})
    assert events(owner.http.post("/api/ai/write", json={"task": "fix", "text": "x"})) == [{"error": "404 model not found"}]
    assert seen[-1]["auth"] == "Bearer sk-local"  # 原样传回来的掩码不会覆盖真的密钥
    assert owner.get("/admin/ai-models") == ["big", "small"]
    member.get("/admin/ai-models", 403)
    owner.req("PATCH", "/admin/settings", json={"ai_hourly_max": 1})
    assert member.http.post("/api/ai/write", json={"task": "fix", "text": "x"}).status_code == 200
    assert member.http.post("/api/ai/write", json={"task": "fix", "text": "x"}).status_code == 429
    owner.req("PATCH", "/admin/settings", json={"ai_hourly_max": 0})


def test_ask_only_uses_visible_pages(owner, member, model):
    """提问只会把提问的人看得到的页面交给模型。"""
    mine, shared = owner.page("保险柜密码"), owner.page("保险柜说明", teamspace_id=owner.boot()["teamspaces"][0]["id"])
    with write_session() as db:
        db.merge(PageText(page_id=mine, text="保险柜密码是 4821"))
        db.merge(PageText(page_id=shared, text="无关的一段\n" * 200 + "保险柜在二楼储物间\n" + "别的内容\n" * 200))
    q = lambda u: (events(u.http.post("/api/ai/ask", json={"workspace_id": owner.ws, "question": "保险柜在哪", "terms": ["保险柜", "在", "哪"]})), seen[-1]["messages"][0]["content"])
    ev, prompt = q(member)
    assert [x["title"] for x in ev[0]["sources"]] == ["保险柜说明"] and "4821" not in prompt and "二楼储物间" in prompt
    ev, prompt = q(owner)
    assert {x["id"] for x in ev[0]["sources"]} == {mine, shared} and "4821" in prompt
    assert TestClient(app, headers={"X-Gotion": "1"}).post("/api/ai/ask", json={"workspace_id": owner.ws, "question": "x", "terms": []}).status_code == 401


def test_ask_reads_properties(owner, model):
    d = owner.database("装备", [{"id": "price", "name": "价格", "type": "number"}])
    owner.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "露营灯", "props": {"price": 129}})
    events(owner.http.post("/api/ai/ask", json={"workspace_id": owner.ws, "question": "露营灯多少钱", "terms": ["露营灯", "多少", "钱"]}))
    assert "价格: 129" in seen[-1]["messages"][0]["content"]


def test_passages():
    text = "\n".join(f"第{i}行 填充" for i in range(200)).replace("第150行 填充", "第150行 目标在这里")
    out = ai.passages(text, ["目标"], 100, 2)
    assert "目标在这里" in out and len(out) < 260
    assert ai.useful(["a", "灯", "灯", " ", "wifi"]) == ["灯", "wifi"]


def test_transcribe(owner, member, model):
    audio = owner.req("POST", "/files", files={"file": ("会议.webm", b"fake-audio", "audio/webm")}, data={"workspace_id": owner.ws})
    ask = {"file_id": audio["id"], "language": "zh"}
    assert owner.req("POST", "/ai/transcribe", 403, json=ask)["code"] == "stt_off"
    base = owner.get("/admin/settings")["values"]["ai_url"]
    owner.req("PATCH", "/admin/settings", json={"stt_url": base, "stt_model": "whisper"})
    try:
        assert owner.get("/boot")["stt"] is True
        # 停顿超过一会儿就另起一段，并带上时间
        assert events(owner.http.post("/api/ai/transcribe", json=ask)) == [{"parts": [{"at": 0, "text": "大家好。开始吧。"}, {"at": 65, "text": "下一项"}]}]
        assert b"fake-audio" in seen[-1]["raw"] and b"whisper" in seen[-1]["raw"]
        owner.req("PATCH", "/admin/settings", json={"stt_model": "plain-model"})
        assert events(owner.http.post("/api/ai/transcribe", json=ask)) == [{"parts": [{"at": 0, "text": "整段文字"}]}]
        text = owner.req("POST", "/files", files={"file": ("a.txt", b"x", "text/plain")}, data={"workspace_id": owner.ws})
        owner.req("POST", "/ai/transcribe", 400, json={"file_id": text["id"]})
        User(f"out{new_id()[:8]}").req("POST", "/ai/transcribe", 404, json=ask)
    finally:
        owner.req("PATCH", "/admin/settings", json={"stt_url": "", "stt_model": ""})


def test_chat_message(owner, model):
    assert chat_message("https://discord.com/api/webhooks/1/x", "@everyone 嗨") == {"content": "@everyone 嗨", "allowed_mentions": {"parse": []}}
    assert chat_message("https://hooks.slack.com/services/x", "<!channel> a&b") == {"text": "&lt;!channel&gt; a&amp;b"}
    assert chat_message("https://open.feishu.cn/open-apis/bot/v2/hook/x", "嗨")["content"] == {"text": "嗨"}
    base = owner.get("/admin/settings")["values"]["ai_url"]
    owner.req("PATCH", "/admin/settings", json={"webhook_allow_private": True})
    did = owner.database("喊人表")
    a = owner.req("POST", f"/databases/{did}/automations", json={"name": "喊人", "trigger": {"type": "row_added"}, "actions": [{"type": "message", "url": base + "/bad/hook", "message": "新：{{title}}"}]})
    owner.tx({"op": "page.create", "id": new_id(), "db_id": did, "title": "买菜"})
    for _ in range(50):
        got = next(x for x in owner.get(f"/databases/{did}/automations") if x["id"] == a["id"])
        if got["last_error"]:
            break
        time.sleep(0.05)
    owner.req("PATCH", "/admin/settings", json={"webhook_allow_private": False})
    assert {"text": "新：买菜"} in seen
    assert "HTTP 400 no_text" in got["last_error"]  # 对方拒收要让人看得到
