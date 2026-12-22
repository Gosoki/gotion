"""越权、泄露、撤权后仍可用、资源耗尽：每条对应一个曾经能利用的漏洞。"""
import io
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import net, tabular, ydoc
from app.db import read_session
from app.errors import ApiError
from app.models import Throttle
from app.perms import MAX_DEPTH, Access
from app.routers.search import _LINK, _META, _attrs, _title
from app.util import new_id
from tests.conftest import User, app


def frame(kind, doc, body=b""):
    return bytes([kind]) + doc.encode() + body


def para(text):
    return ydoc.from_json({"content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]})


def drain(w):
    """发一个 ping，返回 pong 之前收到的全部消息。"""
    w.send_text('{"t":"ping"}')
    out = []
    while True:
        m = w.receive()
        if m["type"] == "websocket.close":
            return [*out, m]
        if "pong" in (m.get("text") or ""):
            return out
        out.append(m)


def kinds(msgs):
    return [m["bytes"][0] for m in msgs if m.get("bytes")]


def ws(u, workspace=None, cid="x"):
    return u.http.websocket_connect(f"/api/ws?workspace={workspace or u.ws}&client={cid}")


def team(owner):
    return owner.boot()["teamspaces"][0]["id"]


def row(u, d, title, **props):
    rid = new_id()
    u.tx({"op": "page.create", "id": rid, "db_id": d, "title": title, "props": props})
    return rid


def records(w):
    """到目前为止收到的条目推送。"""
    return [m for m in (json.loads(x["text"]) for x in w if x.get("text")) if m["type"] == "records" and m["topic"].startswith("db:")]


def rows(u, d):
    return {r["id"]: r for r in u.get(f"/databases/{d}")["rows"]}


# ── 越权 ─────────────────────────────────────────────────
def test_invite_cannot_grant_foreign_page(owner, outsider):
    p = owner.page("机密")
    for role in ("member", "admin", "guest"):
        outsider.req("POST", f"/workspaces/{outsider.ws}/invites", 404, json={"role": role, "page_id": p, "page_role": "full"})
    outsider.get(f"/pages/{p}", 404)


def test_fake_mirror_cannot_touch_other_database(owner, outsider):
    salary = owner.database("薪资", [{"id": "n", "name": "金额", "type": "text"}])
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": salary, "title": "张三", "props": {"n": "100"}})
    for mirror in ("n", "title"):
        d = outsider.database("钓鱼", [{"id": "rel", "name": "r", "type": "relation", "config": {"database_id": salary, "mirror_id": mirror}}])
        got = outsider.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "x", "props": {"rel": [r]}})
        assert r not in {p["id"] for p in got["pages"]}
    assert rows(owner, salary)[r]["props"] == {"n": "100"}


def test_synced_doc_id_cannot_become_page(owner, outsider):
    p, doc = owner.page("同步块在这"), new_id()
    with ws(owner) as w:
        w.send_bytes(frame(8, doc, p.encode()))
        w.send_bytes(frame(1, doc, b"\x00"))
        w.send_bytes(frame(2, doc, para("别人的正文")))
        drain(w)
    src = outsider.page("源")
    outsider.tx({"op": "page.create", "id": doc, "title": "抢"}, expect=409)
    outsider.tx({"op": "page.create", "id": doc, "markdown": "覆盖"}, expect=409)
    outsider.tx({"op": "page.duplicate", "id": src, "new_id": doc}, expect=409)
    with read_session() as db:
        assert "别人的正文".encode() in ydoc.load_state(db, doc)


def test_editor_cannot_take_page_away(owner, member):
    """编辑权限可以移动页面，但不能把它收进自己的私人区，让原主人进不去。"""
    p, sub = owner.page("共享"), None
    sub = owner.page("子页", parent_id=p)
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{member.id}", "role": "edit"})
    mine = member.page("我的")
    member.tx({"op": "page.move", "id": p, "parent_id": mine}, expect=403)
    member.tx({"op": "page.move", "id": sub, "parent_id": mine}, expect=403)
    # 没进回收站的页面，「恢复」什么也不做；进过的回到原主人那里
    owner.tx({"op": "page.trash", "id": p})
    member.tx({"op": "page.restore", "id": sub})
    assert owner.get(f"/pages/{sub}")["page"]["parent_id"] == p
    owner.tx({"op": "page.trash", "id": sub})
    owner.tx({"op": "page.restore", "id": sub})
    got = owner.get(f"/pages/{sub}")["page"]
    assert got["parent_id"] is None and got["owner_id"] == owner.id


def test_viewer_cannot_plant_root_pages(owner):
    guest = owner.invite("plant", role="guest")
    p = owner.page("只读公告")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{guest.id}", "role": "view"})
    guest.tx({"op": "page.duplicate", "id": p, "new_id": new_id()}, expect=403)
    m = owner.invite("plant2")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{m.id}", "role": "view"})
    n = new_id()
    m.tx({"op": "page.duplicate", "id": p, "new_id": n})
    assert m.get(f"/pages/{n}")["page"]["owner_id"] == m.id


def test_removed_member_loses_own_pages(owner):
    u = owner.invite("leaver")
    shared, private = u.page("共享过的"), u.page("只有自己")
    u.req("PUT", f"/pages/{shared}/share", json={"principal": "workspace", "role": "edit"})
    owner.req("DELETE", f"/workspaces/{owner.ws}/members/{u.id}")
    u.get(f"/pages/{shared}", 404)
    u.get(f"/pages/{private}", 404)
    assert owner.get(f"/pages/{shared}")["role"] == "full"
    owner.get(f"/pages/{private}", 404)  # 从没共享过的不会因此交给别人


# ── 撤权立即生效 ─────────────────────────────────────────
def test_revoked_member_ws(owner):
    """从自己另一个工作区连进来的长连接，被移除后也不能再写。"""
    u = owner.invite("revoked")
    p = owner.page("团队页", teamspace_id=team(owner))
    own = u.req("POST", "/workspaces", json={"name": "own"})["id"]
    with ws(u, own) as w:
        w.send_bytes(frame(1, p, b"\x00"))
        assert 5 in kinds(drain(w))
        owner.req("DELETE", f"/workspaces/{owner.ws}/members/{u.id}")
        time.sleep(0.3)
        w.send_bytes(frame(2, p, para("离职后写入")))
        assert 7 not in kinds(drain(w))
    assert "离职后写入".encode() not in owner.req("GET", f"/docs/{p}").content


@pytest.mark.parametrize("how", ["disable", "logout", "password"])
def test_ended_session_closes_ws(owner, how):
    u = owner.invite(f"ended-{how}")
    with ws(u, owner.ws) as w:
        drain(w)
        if how == "disable":
            owner.req("PATCH", f"/admin/users/{u.id}", json={"disabled": True})
        elif how == "logout":
            u.req("POST", "/auth/logout")
        else:
            token = owner.req("POST", f"/admin/users/{u.id}/reset-link")["token"]
            u.req("POST", "/auth/reset", json={"token": token, "password": "another-pass"})
        time.sleep(0.3)
        assert drain(w)[-1].get("code") == 4401


# ── 泄露 ─────────────────────────────────────────────────
def test_restricted_row_not_pushed(owner, member):
    d = owner.database("人事", [{"id": "t", "name": "t", "type": "text"}], teamspace_id=team(owner))
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": d, "title": "行"})
    with ws(member, owner.ws) as w:
        w.send_text(json.dumps({"t": "sub", "topic": f"db:{d}"}))
        drain(w)
        owner.req("PUT", f"/pages/{r}/inherit", json={"inherit": False})
        owner.tx({"op": "page.props", "id": r, "set": {"t": "受限机密"}})
        time.sleep(0.3)
        got = [json.loads(m["text"]) for m in drain(w) if m.get("text")]
    assert "受限机密" not in json.dumps(got, ensure_ascii=False)
    assert any(r in (m.get("purged") or []) for m in got)  # 对方那边随即移除这一行


def test_strangers_never_join_doc(owner, outsider):
    p = owner.page("私密实时")
    with ws(owner, cid="a") as mine, ws(outsider, cid="b") as spy:
        mine.send_bytes(frame(1, p, b"\x00"))
        drain(mine)
        got = []
        for i in range(20):
            spy.send_bytes(frame(1, p, b"\x00"))
            mine.send_bytes(frame(2, p, para(f"第{i}段")))
            got += kinds(drain(spy))
    assert set(got) == {6}  # 只收到「无权限」


def test_public_page_hides_internals(owner, outsider):
    d = owner.database("公开库", [{"id": "old", "name": "旧列", "type": "text"}, {"id": "b", "name": "按钮", "type": "button", "config": {"actions": [{"type": "webhook", "url": "https://hook.example/secret"}]}}])
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": d, "title": "行", "props": {"old": "删掉的内容"}})
    owner.tx({"op": "prop.delete", "database_id": d, "id": "old"})
    did = new_id()
    owner.req("POST", f"/pages/{d}/discussions", json={"id": did, "body": [{"t": "text", "v": "内部讨论"}]})
    owner.req("PUT", f"/pages/{d}/publish", json={"enabled": True, "slug": "open-db"})
    anon = User.__new__(User)
    from tests.conftest import TestClient, _main
    anon.http = TestClient(app)
    anon.http.portal = _main.portal
    for u in (anon, outsider):
        text = json.dumps([u.get(f"/databases/{d}"), u.get(f"/databases/{d}/rows"), u.get(f"/pages/{d}"), u.get(f"/pages/{r}")], ensure_ascii=False)
        assert "删掉的内容" not in text and "secret" not in text
    outsider.get(f"/pages/{d}/discussions", 403)
    outsider.get(f"/pages/{d}/activity", 403)
    owner.tx({"op": "page.trash", "id": d})
    for path in (f"/databases/{d}", f"/databases/{d}/rows", f"/docs/{d}", "/public/open-db", f"/pages/{r}"):
        anon.get(path, 404)
    assert "公开库" not in anon.http.get("/s/open-db").text


def test_avatar_cannot_unlock_file(owner, outsider):
    f = owner.req("POST", "/files", files={"file": ("机密.txt", b"secret")}, data={"workspace_id": owner.ws})
    outsider.req("PATCH", "/me", json={"avatar": f["url"]})
    assert outsider.http.get(f["url"]).status_code == 404
    outsider.req("PATCH", "/me", json={"avatar": None})


def test_home_and_inbox_respect_revocation(owner, member):
    d = owner.database("任务", [{"id": "who", "name": "负责人", "type": "person"}], teamspace_id=team(owner))
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": d, "title": "交接", "props": {"who": [member.id]}})
    assert r in {t["id"] for t in member.get(f"/workspaces/{owner.ws}/home")["tasks"]}
    owner.req("PUT", f"/pages/{r}/inherit", json={"inherit": False})
    owner.tx({"op": "page.update", "id": r, "set": {"title": "裁员名单"}})
    assert "裁员名单" not in json.dumps([member.get(f"/workspaces/{owner.ws}/home"), member.get(f"/workspaces/{owner.ws}/inbox")], ensure_ascii=False)


def test_guest_sees_no_emails(owner):
    g = owner.invite("peek", role="guest")
    assert all(not m["email"] for m in g.boot(owner.ws)["members"])


# ── 资源耗尽 ─────────────────────────────────────────────
def test_broken_update_is_dropped(owner):
    p = owner.page("坏帧", markdown="原来的内容")
    with ws(owner) as w:
        w.send_bytes(frame(1, p, b"\x00"))
        drain(w)
        w.send_bytes(frame(2, p, b"\xff\xff\xff\xff\x01garbage"))
        assert 7 not in kinds(drain(w))
    assert "原来的内容" in owner.get(f"/pages/{p}/markdown")["markdown"]


def test_depth_limit(owner):
    ids = [new_id() for _ in range(MAX_DEPTH)]
    owner.tx(*({"op": "page.create", "id": i, "title": "层", **({"parent_id": ids[n - 1]} if n else {})} for n, i in enumerate(ids)))
    owner.tx({"op": "page.create", "id": new_id(), "parent_id": ids[-1]}, expect=400)
    top = owner.page("顶")
    owner.tx({"op": "page.move", "id": ids[0], "parent_id": top}, expect=400)
    with read_session() as db:
        assert Access(db, owner.id).role(ids[-1]) == 5
    owner.tx({"op": "page.trash", "id": ids[0]})


def test_preview_regex_is_linear():
    for evil in ("<meta " * 100_000, "<title>" * 90_000, "<link " * 100_000, "<meta " + "a" * 600_000 + ">", ("<meta " + "a" * 3990 + ">") * 150, "<title" * 100_000):
        t = time.perf_counter()
        [_attrs(x) for x in _META.findall(evil) + _LINK.findall(evil)]
        _title(evil)
        assert time.perf_counter() - t < 1, evil[:20]
    assert _title("<head><TITLE lang=zh>标题 &amp; 副题</title>") == "标题 & 副题"


def test_sparse_sheet_is_rejected():
    from openpyxl import Workbook
    wb = Workbook()
    for i in range(1, 1200):
        wb.active.cell(i, 16384, "x")
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ApiError) as e:
        tabular.parse("a.xlsx", buf.getvalue())
    assert e.value.code == "too_large"
    with pytest.raises(ApiError):
        tabular.parse("a.csv", (b"," * 20_000 + b"x\n") + b"a\n" * 5000)
    wb = Workbook()
    wb.active.append(["名", "数"])
    wb.active.cell(1_000_000, 1, "远处的一行")
    buf = io.BytesIO()
    wb.save(buf)
    assert tabular.parse("a.xlsx", buf.getvalue()) == (["名", "数"], [["远处的一行", ""]])


def test_zip_budget(owner):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.md", b"0" * 30_000_000)
    owner.req("PATCH", "/admin/settings", json={"max_upload_mb": 5})
    try:
        r = owner.req("POST", f"/workspaces/{owner.ws}/import", 400, files={"upload": ("a.zip", buf.getvalue())})
        assert r["code"] == "too_large"
        owner.req("POST", "/files", 413, files={"file": ("a.bin", b"0" * 7_000_000)}, data={"workspace_id": owner.ws})
    finally:
        owner.req("PATCH", "/admin/settings", json={"max_upload_mb": 200})


def test_rich_text_is_linear():
    from app import markdown_in
    t = time.perf_counter()
    js = markdown_in.parse("a **b** " * 4000)
    assert ydoc.to_json(ydoc.from_json(js))["content"][0]["content"][:2] == [{"type": "text", "text": "a "}, {"type": "text", "text": "b", "marks": [{"type": "bold"}]}]
    assert time.perf_counter() - t < 5


def test_slow_drip_times_out(monkeypatch):
    import socket
    import threading
    s = socket.create_server(("127.0.0.1", 0))

    def drip():
        c, _ = s.accept()
        try:
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
            for _ in range(100):
                c.sendall(b"x")
                time.sleep(0.2)
        except OSError:
            pass
    threading.Thread(target=drip, daemon=True).start()
    t = time.perf_counter()
    with pytest.raises(ApiError):
        net.fetch("GET", f"http://127.0.0.1:{s.getsockname()[1]}/", allow_private=True, total=1)
    assert time.perf_counter() - t < 3


def test_huge_picture_has_no_thumbnail(owner):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("1", (9000, 9000)).save(buf, "PNG")
    f = owner.req("POST", "/files", files={"file": ("大.png", buf.getvalue())}, data={"workspace_id": owner.ws})
    assert owner.http.get(f["url"] + "?w=128").headers["content-type"] == "image/png"


def test_anonymous_upload_rejected_early():
    from tests.conftest import TestClient
    c = TestClient(app, headers={"X-Gotion": "1"})
    assert c.post("/api/files", files={"file": ("a", b"x")}, data={"workspace_id": "x"}).status_code == 401


# ── 并发 ─────────────────────────────────────────────────
def _together(n, fn):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(fn, range(n)))


def test_invite_uses_are_exact(owner):
    inv = owner.req("POST", f"/workspaces/{owner.ws}/invites", json={"role": "member", "max_uses": 1})
    us = [User(f"race{i}") for i in range(5)]
    codes = _together(5, lambda i: us[i].http.post(f"/api/invites/{inv['token']}/accept").status_code)
    assert sorted(codes) == [200, 400, 400, 400, 400]


def test_form_numbers_and_throttle(owner):
    """同时提交表单：编号不重复，限流计数不报错；数字 0 是有效回答。"""
    d, v = new_id(), new_id()
    owner.tx({"op": "page.create", "id": d, "kind": "database", "title": "报名", "properties": [{"id": "title", "name": "名", "type": "title"}, {"id": "n", "name": "几个人", "type": "number"}],
              "views": [{"id": v, "name": "表单", "type": "form", "config": {"public": True, "questions": [{"id": "title"}, {"id": "n", "required": True}]}}]})
    codes = _together(8, lambda i: owner.http.post(f"/api/forms/{v}", json={"values": {"title": f"人{i}", "n": 0}}).status_code)
    assert codes == [200] * 8
    got = rows(owner, d).values()
    assert len({r["num"] for r in got}) == 8 and all(r["props"]["n"] == 0 for r in got)
    with read_session() as db:
        assert db.get(Throttle, "form:testclient").count == 8


def test_api_patch_keeps_concurrent_edits(owner):
    """API 与界面同时改同一行的不同属性，谁的都不能丢。"""
    from tests.conftest import TestClient, _main
    d = owner.database("并发", [{"id": "a", "name": "甲", "type": "number"}, {"id": "b", "name": "乙", "type": "number"}])
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": d})
    tok = owner.req("POST", f"/workspaces/{owner.ws}/tokens", json={"name": "race"})["token"]
    api = TestClient(app, headers={"Authorization": f"Bearer {tok}"})
    api.portal = _main.portal
    for i in range(1, 11):
        _together(2, lambda k: owner.tx({"op": "page.props", "id": r, "set": {"a": i}}) if k else api.patch(f"/api/v1/pages/{r}", json={"properties": {"乙": i}}))
        assert rows(owner, d)[r]["props"] == {"a": i, "b": i}


def test_opposite_moves_cannot_loop(owner):
    for _ in range(6):
        a, b = owner.page("a"), owner.page("b")
        _together(2, lambda k: owner.http.post("/api/tx", json={"workspace_id": owner.ws, "ops": [{"op": "page.move", "id": (a, b)[k], "parent_id": (b, a)[k]}]}))
        owner.get(f"/pages/{a}")
        owner.get(f"/pages/{b}")


def test_row_access_rules(owner):
    """条目规则：只看得到与自己相关的条目，读取、搜索、任务、实时推送、改动都按人判断。"""
    ann, bob = owner.invite("rules-ann"), owner.invite("rules-bob")
    ts = owner.boot()["teamspaces"][0]["id"]
    d = owner.database("工单", [{"id": "who", "name": "负责人", "type": "person"}, {"id": "memo", "name": "备注", "type": "text"}], teamspace_id=ts)
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "view"})
    owner.req("PUT", f"/pages/{d}/inherit", json={"inherit": False})
    a, b = row(owner, d, "安的工单", who=[ann.id]), row(owner, d, "波的工单", who=[bob.id])
    seen = lambda u: {r["title"] for r in u.get(f"/databases/{d}")["rows"]}  # noqa: E731
    assert seen(ann) == {"安的工单", "波的工单"}
    rules = {"restrict": True, "rules": [{"by": "who", "role": "content"}, {"by": "created_by", "role": "content"}]}
    ann.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": rules}}}, expect=403)
    for bad in ({"rules": [{"by": "memo", "role": "view"}]}, {"rules": [{"by": "who", "role": "full"}]}):
        owner.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": bad}}}, expect=400)
    owner.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": rules}}})
    assert seen(owner) == {"安的工单", "波的工单"} and seen(ann) == {"安的工单"}
    assert ann.get(f"/databases/{d}")["roles"] == {a: "content"}
    ann.get(f"/pages/{b}", 404)
    assert ann.get(f"/pages/{a}")["role"] == "content"
    assert [r["title"] for r in ann.get(f"/workspaces/{owner.ws}/search?q=的工单")["results"]] == ["安的工单"]
    assert [r["title"] for r in ann.get(f"/workspaces/{owner.ws}/home")["tasks"]] == ["安的工单"]
    ann.tx({"op": "page.props", "id": b, "set": {"memo": "x"}}, expect=404)
    assert "波的工单" not in ann.http.get(f"/api/pages/{d}/export?format=csv").text
    ann.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "x"}, expect=403)  # 只能看的人不能新建
    with ws(ann, owner.ws, "ra") as wa, ws(bob, owner.ws, "rb") as wb:
        def got(w):
            time.sleep(0.3)
            return drain(w)
        for w in (wa, wb):
            w.send_text(json.dumps({"t": "sub", "topic": f"db:{d}"}))
        wa.send_bytes(frame(1, a, b"\x00"))
        assert [m["bytes"][33:] for m in got(wa) if m.get("bytes") and m["bytes"][0] == 6] == [b"write"]
        got(wb)
        owner.tx({"op": "page.props", "id": a, "set": {"memo": "机密"}})
        r = records(got(wa))[-1]
        assert r["pages"][0]["props"]["memo"] == "机密" and r["roles"] == {a: "content"} and "guard" not in r
        x = got(wb)
        assert records(x)[-1]["pages"] == [] and records(x)[-1]["purged"] == [a] and "机密" not in str(x)
        # 转交：安立刻失去这条（连同打开着的正文），波立刻得到
        owner.tx({"op": "page.props", "id": a, "set": {"who": [bob.id]}})
        assert records(got(wb))[-1]["pages"][0]["id"] == a
        x = got(wa)
        assert records(x)[-1]["purged"] == [a] and [m["bytes"][33:] for m in x if m.get("bytes")] == [b"none"]
    assert seen(ann) == set() and seen(bob) == {"安的工单", "波的工单"}
    # 可以新建、只看自己的；自己把自己移出去之后也看不到
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "content"})
    mine = row(ann, d, "安新建的")
    assert seen(ann) == {"安新建的"} and "安新建的" not in seen(bob)
    owner.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": {"restrict": True, "rules": [{"by": "who", "role": "content"}]}}}})
    assert ann.tx({"op": "page.create", "id": (gone := new_id()), "db_id": d, "title": "投进去就看不到"})["purged"] == [gone]
    owner.tx({"op": "page.props", "id": mine, "set": {"who": [ann.id]}})
    assert ann.tx({"op": "page.props", "id": mine, "set": {"who": None}})["purged"] == [mine]
    # 只加权限、不限制可见范围
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "view"})
    owner.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": {"restrict": False, "rules": [{"by": "who", "role": "content"}]}}}})
    assert len(seen(ann)) == 4
    ann.tx({"op": "page.props", "id": b, "set": {"memo": "x"}}, expect=403)
    bob.tx({"op": "page.props", "id": b, "set": {"memo": "x"}})
    # 人员列删掉后，规则不再给任何人权限
    owner.tx({"op": "prop.delete", "database_id": d, "id": "who"})
    bob.tx({"op": "page.props", "id": b, "set": {"memo": "y"}}, expect=403)
    # 整表限制下，匿名访客看不到任何条目
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "public", "role": "view"})
    owner.tx({"op": "page.update", "id": d, "set": {"settings": {"row_access": {"restrict": True, "rules": []}}}})
    assert TestClient(app).get(f"/api/databases/{d}").json()["rows"] == []
