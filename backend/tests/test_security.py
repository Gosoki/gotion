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


def test_column_limits(owner):
    """列限制：隐藏的列从任何出口都拿不到，只读的列改不了，也绕不过去。"""
    ann, chief = owner.invite("cols-ann"), owner.invite("cols-chief")
    ts = owner.boot()["teamspaces"][0]["id"]
    opts = {"options": [{"id": "no", "name": "待批"}, {"id": "yes", "name": "已批"}]}
    d = owner.database("报销", [{"id": "pay", "name": "暗号列", "type": "text"}, {"id": "due", "name": "暗号日期", "type": "date"}, {"id": "who", "name": "暗号人员", "type": "person"}, {"id": "ref", "name": "暗号链接", "type": "page_ref"},
                               {"id": "ok", "name": "审批", "type": "select", "config": opts}, {"id": "memo", "name": "备注", "type": "text"},
                               {"id": "btn", "name": "批准", "type": "button", "config": {"actions": [{"type": "set_props", "set": {"ok": "yes"}}]}}], teamspace_id=ts)
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "content"})
    owner.req("PUT", f"/pages/{d}/share", json={"principal": f"user:{chief.id}", "role": "edit"})
    owner.req("PUT", f"/pages/{d}/inherit", json={"inherit": False})
    target = owner.page("被引用", teamspace_id=ts)
    a = row(owner, d, "出差", pay="zzsecret", due={"start": "2099-01-02", "remind": "1d"}, who=[ann.id], ref=[target], ok="no", memo="公开备注")
    limit = lambda pid, mode: {"op": "prop.update", "database_id": d, "id": pid, "set": {"config": {"restrict": mode}}}  # noqa: E731
    hits = lambda u, q: [r["id"] for r in u.get(f"/workspaces/{owner.ws}/search?q={q}")["results"]]  # noqa: E731
    assert hits(ann, "zzsecret") == [a] and len(ann.get(f"/pages/{target}/backlinks")) == 1
    assert len(ann.get(f"/workspaces/{owner.ws}/home")["reminders"]) == 1
    link = row(owner, d, "备注里有链接", pay="zzsecret", memo=f"见 [[{target}]]")
    feed = ann.req("POST", f"/databases/{d}/calendar/due")["token"]
    ann.tx(limit("pay", "hidden"), expect=403)
    owner.tx(limit("title", "hidden"), expect=400)
    owner.tx(limit("pay", "all"), expect=400)

    with ws(ann, owner.ws, "ca") as wa, ws(chief, owner.ws, "cb") as wb:
        def got(w):
            time.sleep(0.3)
            return drain(w)
        for w in (wa, wb):
            w.send_text(json.dumps({"t": "sub", "topic": f"db:{d}"}))
            w.send_text(json.dumps({"t": "sub", "topic": f"page:{a}"}))
            got(w)
        owner.tx(*(limit(k, "hidden") for k in ("pay", "due", "who", "ref")), limit("ok", "locked"))
        x = got(wa)
        assert "暗号" not in str(x) and any('"reload"' in m.get("text", "") for m in x)
        assert "暗号列" in str(got(wb))
        owner.tx({"op": "page.props", "id": a, "set": {"pay": "zzsecret 二号", "memo": "新备注"}})
        x = got(wa)
        assert "新备注" in str(x) and "zzsecret" not in str(x)
        assert "zzsecret 二号" in str(got(wb))
        owner.tx({"op": "prop.update", "database_id": d, "id": "pay", "set": {"name": "暗号列二"}})
        assert "暗号" not in str(got(wa)) and "暗号列二" in str(got(wb))
        # 正文变更触发的推送也一样
        owner.req("PUT", f"/pages/{a}/inherit", json={"inherit": True})
        assert "zzsecret" not in str(got(wa))

    # 读取：逐个出口找暗号
    raw = ann.req("POST", f"/workspaces/{owner.ws}/tokens", json={"name": "t"})["token"]
    api = TestClient(app, headers={"Authorization": f"Bearer {raw}"})
    ann.req("PUT", f"/pages/{a}/visit")
    ann.req("PUT", f"/pages/{a}/favorite", json={"on": True})
    w = owner.ws
    spots = [ann.http.get("/api" + p) for p in (f"/databases/{d}", f"/databases/{d}/rows", f"/pages/{a}", f"/pages/{d}", f"/workspaces/{w}/boot", f"/workspaces/{w}/home", f"/pages/{a}/activity",
                                                 f"/pages/{a}/export?format=md", f"/pages/{a}/markdown", f"/pages/{target}/backlinks")]
    spots += [ann.http.post("/api/pages/lookup", json={"ids": [a, d]}), api.get(f"/api/v1/pages/{a}"), api.get(f"/api/v1/databases/{d}"), api.post(f"/api/v1/databases/{d}/query", json={}), api.get("/api/v1/search?q=出差")]
    for r in spots:
        assert r.status_code == 200, r.text
        assert "zzsecret" not in r.text and "暗号" not in r.text and "2099-01" not in r.text, r.url
    zipped = ann.http.get(f"/api/pages/{d}/export?format=csv&subpages=true").content
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        text = "".join(z.read(n).decode() for n in z.namelist())
    assert "新备注" in text and "zzsecret" not in text and "暗号" not in text
    assert hits(ann, "zzsecret") == [] and hits(ann, "新备注") == [a]
    assert [(x["page"]["id"], x["via"]) for x in ann.get(f"/pages/{target}/backlinks")] == [(link, ["备注"])]
    assert ann.get(f"/pages/{target}")["backlinks"] == 1  # 数目里也不算隐藏列的链接
    assert ann.http.get(f"/api/calendar/{feed}.ics").status_code == 404
    ann.req("POST", f"/databases/{d}/calendar/due", 400)
    assert ann.get(f"/workspaces/{w}/home")["tasks"] == ann.get(f"/workspaces/{w}/home")["reminders"] == []
    # 能改结构的人照常
    assert "zzsecret" in chief.http.get(f"/api/databases/{d}").text and "暗号列二" in chief.http.get(f"/api/pages/{a}").text

    # 写入：隐藏的列当作不存在，只读的列改不了；没变的值不算改
    out = ann.tx({"op": "page.props", "id": a, "set": {"memo": "安改的", "ok": "no"}})
    assert "zzsecret" not in str(out) and out["pages"][0]["props"] == {"memo": "安改的", "ok": "no"}
    ann.tx({"op": "page.props", "id": a, "set": {"pay": "x"}}, expect=400)
    ann.tx({"op": "page.props", "id": a, "set": {"ok": "yes"}}, expect=403)
    ann.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "x", "props": {"ok": "yes"}}, expect=403)
    assert api.patch(f"/api/v1/pages/{a}", json={"properties": {"审批": "已批"}}).status_code == 403
    assert api.patch(f"/api/v1/pages/{a}", json={"properties": {"暗号列二": "x"}}).status_code == 400
    ann.req("POST", f"/databases/{d}/import", 403, files={"file": ("a.csv", "名称,审批\nx,已批\n", "text/csv")})
    # 绕路：复制一条已批准的、把它变成模板、把整张表复制走、移到自己的表里
    owner.tx({"op": "page.props", "id": a, "set": {"ok": "yes"}})
    assert ann.tx({"op": "page.duplicate", "id": a, "new_id": (c := new_id())})["pages"][0]["props"] == {"memo": "安改的"}
    assert set(owner.get(f"/pages/{c}")["page"]["props"]) == {"memo"}
    ann.tx({"op": "page.update", "id": a, "set": {"is_template": True}}, expect=403)
    ann.tx({"op": "page.duplicate", "id": d, "new_id": (mine := new_id())})
    copy = ann.http.get(f"/api/databases/{mine}").text
    assert "安改的" in copy and "zzsecret" not in copy and "暗号" not in copy
    owner.req("PUT", f"/pages/{a}/share", json={"principal": f"user:{ann.id}", "role": "full"})
    assert "zzsecret" not in ann.http.get(f"/api/pages/{a}").text  # 只对这一行有完全权限，仍看不到隐藏列
    own = ann.database("同名列", [{"id": "p1", "name": "暗号列二", "type": "text"}, {"id": "p2", "name": "备注", "type": "text"}])
    ann.tx({"op": "page.move", "id": a, "db_id": own}, expect=403)  # 移走再移回会清掉隐藏列和只读列
    ann.tx({"op": "page.move", "id": a, "db_id": None, "parent_id": None}, expect=403)
    assert owner.get(f"/pages/{a}")["page"]["props"]["pay"].startswith("zzsecret")
    free = row(owner, d, "没有受限内容", memo="随便移")
    owner.req("PUT", f"/pages/{free}/share", json={"principal": f"user:{ann.id}", "role": "full"})
    ann.tx({"op": "page.move", "id": free, "db_id": own})
    assert ann.get(f"/pages/{free}")["page"]["props"] == {"p2": "随便移"}
    owner.tx({"op": "page.move", "id": link, "db_id": None, "parent_id": None, "teamspace_id": ts})
    assert "zzsecret" not in ann.http.get(f"/api/pages/{link}").text
    # 按钮是能改结构的人配好的：按得动；按钮本身也能限制
    b = row(owner, d, "第二条", pay="zzsecret", ok="no")
    out = ann.req("POST", "/buttons/run", json={"page_id": b, "prop_id": "btn"})
    assert "error" not in out and "zzsecret" not in str(out) and owner.get(f"/pages/{b}")["page"]["props"]["ok"] == "yes"
    owner.tx(limit("btn", "locked"))
    ann.req("POST", "/buttons/run", 403, json={"page_id": b, "prop_id": "btn"})
    # 模板里预设的只读列照样生效；换类型不会放开限制
    tpl = row(owner, d, "模板", ok="no", pay="zzsecret")
    owner.tx({"op": "page.update", "id": tpl, "set": {"is_template": True}})
    out = ann.tx({"op": "page.create", "id": (e := new_id()), "db_id": d, "title": "照模板", "template_id": tpl})
    assert "zzsecret" not in str(out) and owner.get(f"/pages/{e}")["page"]["props"] == {"ok": "no", "pay": "zzsecret"}
    owner.tx({"op": "prop.convert", "database_id": d, "id": "pay", "type": "url", "config": {}})
    assert "zzsecret" not in ann.http.get(f"/api/databases/{d}").text
    assert "restricted_conversion" in str(owner.tx({"op": "prop.convert", "database_id": d, "id": "pay", "type": "created_time", "config": {}}, expect=400))
    # 公开出去也看不到
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "public", "role": "view"})
    anon = TestClient(app)
    assert "第二条" in anon.get(f"/api/databases/{d}").text and "zzsecret" not in anon.get(f"/api/databases/{d}").text + anon.get(f"/api/pages/{b}").text
    # 放开之后全部恢复
    owner.tx(limit("pay", None), limit("ok", None))
    assert "zzsecret" in ann.http.get(f"/api/databases/{d}").text and b in hits(ann, "zzsecret")
    ann.tx({"op": "page.props", "id": b, "set": {"ok": "no"}})


def test_column_limits_on_two_way_relation(owner):
    """双向关联两边存着同样的内容：限制一边，另一边跟着限制；从另一边也不能改动只读的列。"""
    ann = owner.invite("cols-rel")
    ts = owner.boot()["teamspaces"][0]["id"]
    a, b = owner.database("甲", teamspace_id=ts), owner.database("乙", teamspace_id=ts)
    owner.tx({"op": "prop.create", "database_id": a, "id": "x", "name": "乙们", "type": "relation", "config": {"database_id": b, "mirror_id": "y"}},
             {"op": "prop.create", "database_id": b, "id": "y", "name": "甲们", "type": "relation", "config": {"database_id": a, "mirror_id": "x"}})
    for i in (a, b):
        owner.req("PUT", f"/pages/{i}/share", json={"principal": "workspace", "role": "content"})
        owner.req("PUT", f"/pages/{i}/inherit", json={"inherit": False})
    rb = row(owner, b, "乙一")
    ra = row(owner, a, "甲一", x=[rb])
    owner.tx({"op": "prop.update", "database_id": a, "id": "x", "set": {"config": {"restrict": "hidden"}}})
    assert "props" not in ann.get(f"/pages/{rb}")["page"] or "y" not in ann.get(f"/pages/{rb}")["page"]["props"]
    assert owner.get(f"/pages/{rb}")["page"]["props"] == {"y": [ra]}
    owner.tx({"op": "prop.update", "database_id": a, "id": "x", "set": {"config": {"restrict": "locked"}}})
    # 只管得到乙的人放开自己这边，甲那边仍然只读
    owner.req("PUT", f"/pages/{b}/share", json={"principal": f"user:{ann.id}", "role": "edit"})
    ann.tx({"op": "prop.update", "database_id": b, "id": "y", "set": {"config": {"restrict": None}}})
    assert owner.get(f"/databases/{a}")["props"][1]["config"]["restrict"] == "locked"
    ann.tx({"op": "page.props", "id": rb, "set": {"y": []}}, expect=403)
    assert owner.get(f"/pages/{ra}")["page"]["props"] == {"x": [rb]}


def test_property_discussions_follow_column_limits(owner):
    """可以对某个属性留言；那一列对谁隐藏，讨论、推送、通知就对谁隐藏。"""
    ann = owner.invite("cols-talk")
    ts = owner.boot()["teamspaces"][0]["id"]
    d = owner.database("留言", [{"id": "pay", "name": "底价", "type": "text"}, {"id": "memo", "name": "备注", "type": "text"}], teamspace_id=ts)
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "content"})
    owner.req("PUT", f"/pages/{d}/inherit", json={"inherit": False})
    a = row(owner, d, "甲")
    say = lambda u, k, text, expect=200: u.req("POST", f"/pages/{a}/discussions", expect, json={"id": (i := new_id()), "anchor": {"prop": k}, "body": [{"t": "text", "v": text}, {"t": "user", "id": ann.id}]}) and i  # noqa: E731
    say(owner, "nope", "x", 400)
    owner.req("POST", f"/pages/{d}/discussions", 400, json={"id": new_id(), "anchor": {"prop": "pay"}, "body": [{"t": "text", "v": "x"}]})
    old = say(ann, "pay", "这价格对吗")
    owner.tx({"op": "prop.update", "database_id": d, "id": "pay", "set": {"config": {"restrict": "hidden"}}})
    with ws(ann, owner.ws, "ta") as wa:
        wa.send_text(json.dumps({"t": "sub", "topic": f"page:{a}"}))
        time.sleep(0.3)
        drain(wa)
        say(owner, "pay", "暗号留言")
        shown = say(owner, "memo", "看得到的留言")
        time.sleep(0.3)
        x = str(drain(wa))
        assert "看得到的留言" in x and "暗号留言" not in x
    assert [t["id"] for t in ann.get(f"/pages/{a}/discussions")] == [shown] and len(owner.get(f"/pages/{a}/discussions")) == 3
    assert "暗号留言" not in ann.http.get(f"/api/workspaces/{owner.ws}/inbox").text
    # 角标的数字也只数看得到的；看不到的条目连编号都不给
    count = lambda u: (u.get(f"/databases/{d}/comment-counts"), u.get(f"/pages/{a}")["open_comments"])  # noqa: E731
    assert count(ann) == ({a: 1}, 1) and count(owner) == ({a: 3}, 3)
    b = row(owner, d, "乙")
    owner.req("POST", f"/pages/{b}/discussions", json={"id": new_id(), "anchor": None, "body": [{"t": "text", "v": "x"}]})
    owner.req("PUT", f"/pages/{b}/inherit", json={"inherit": False})
    assert count(ann)[0] == {a: 1} and count(owner)[0] == {a: 3, b: 1}
    ann.req("POST", f"/discussions/{old}/comments", 404, json={"body": [{"t": "text", "v": "x"}]})
    say(ann, "pay", "x", 400)


def test_database_activity(owner):
    """整张表的改动记录：看不到的列和条目不出现，移走的条目不带着原来那张表的隐藏列一起露出去。"""
    ann = owner.invite("log-ann")
    ts = owner.boot()["teamspaces"][0]["id"]
    d, other = owner.database("流水", [{"id": "pay", "name": "底价", "type": "text"}, {"id": "memo", "name": "备注", "type": "text"}], teamspace_id=ts), owner.database("别处", teamspace_id=ts)
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "content"})
    owner.req("PUT", f"/pages/{d}/inherit", json={"inherit": False})
    a, private = row(owner, d, "甲"), row(owner, d, "只给自己看")
    owner.tx({"op": "page.props", "id": a, "set": {"pay": "300", "memo": "先记着"}})
    owner.tx({"op": "page.props", "id": private, "set": {"memo": "悄悄话"}})
    owner.req("PUT", f"/pages/{private}/inherit", json={"inherit": False})
    log = lambda u, q="": u.get(f"/databases/{d}/activity{q}")  # noqa: E731
    changes = lambda u: [(x["page_id"], x["data"]) for x in log(u)["items"] if x["type"] == "props"]  # noqa: E731
    assert changes(ann) == [(a, {"pay": [None, "300"], "memo": [None, "先记着"]})] and len(changes(owner)) == 2
    owner.tx({"op": "prop.update", "database_id": d, "id": "pay", "set": {"config": {"restrict": "hidden"}}})
    assert changes(ann) == [(a, {"memo": [None, "先记着"]})] and "300" in str(changes(owner))
    # 一页一页取，不重不漏
    got, cur = [], ""
    while cur is not None:
        r = log(owner, f"?size=2&before={cur}")
        got, cur = got + [x["id"] for x in r["items"]], r["next"]
    assert got == [x["id"] for x in log(owner)["items"]] and len(set(got)) == len(got) >= 5
    assert log(owner, f"?user={ann.id}")["items"] == [] and owner.req("GET", f"/databases/{d}/activity?before=x~y", 400)
    # 移到别的表：原来那张表里的隐藏列仍然不给看
    owner.tx({"op": "page.move", "id": a, "db_id": other})
    assert "300" not in str(ann.get(f"/pages/{a}/activity")) and "300" in str(owner.get(f"/pages/{a}/activity"))
    # 只能看的人看不了；进回收站的条目只有能恢复的人看得到
    owner.tx({"op": "page.trash", "id": a})
    assert next(x for x in log(ann)["items"] if x["page_id"] == a)["trashed"]
    owner.req("PUT", f"/pages/{d}/share", json={"principal": "workspace", "role": "view"})
    ann.req("GET", f"/databases/{d}/activity", 403)


def test_export_lock(owner):
    """限制导出后，只有管理员能导出；开关留有记录。"""
    ann, p = owner.invite("export-ann"), owner.page("机密", teamspace_id=owner.boot()["teamspaces"][0]["id"])
    paths = [f"/pages/{p}/export?format=md", f"/pages/{p}/print", f"/workspaces/{owner.ws}/export"]
    get = lambda u, x: u.http.get(f"/api{x}").status_code  # noqa: E731
    assert [get(ann, x) for x in paths] == [200] * 3
    ann.req("PATCH", f"/workspaces/{owner.ws}", 403, json={"settings": {"no_export": True}})
    owner.req("PATCH", f"/workspaces/{owner.ws}", json={"settings": {"no_export": True}})
    assert [get(ann, x) for x in paths] == [403] * 3 and [get(owner, x) for x in paths] == [200] * 3
    assert "workspace.no_export" in str(owner.get(f"/workspaces/{owner.ws}/audit"))
    ann.req("POST", f"/pages/{p}/copy-to", 403, json={"workspace_id": ann.req("POST", "/workspaces", json={"name": "自己的"})["id"]})  # 复制到自己的工作区再导出也不行
    ann.req("POST", f"/pages/{p}/copy-to", json={"workspace_id": owner.ws})


def test_column_limits_survive_moves(owner):
    """条目换了表，旧记录、旧留言里的列仍按原来那张表的权限算；换表后的改动不并进换表前的记录。"""
    ann = owner.invite("cols-move")
    ts = owner.boot()["teamspaces"][0]["id"]
    cols = [{"id": "pay", "name": "底价", "type": "text"}, {"id": "memo", "name": "备注", "type": "text"}]
    a, b = owner.database("甲", cols, teamspace_id=ts), owner.database("乙", [{**cols[0], "id": "pay2"}, {**cols[1], "id": "memo2"}], teamspace_id=ts)
    for i in (a, b):
        owner.req("PUT", f"/pages/{i}/share", json={"principal": "workspace", "role": "content"})
        owner.req("PUT", f"/pages/{i}/inherit", json={"inherit": False})
    r = row(owner, a, "条目")
    for i, k in ((a, "pay"), (b, "pay2")):
        owner.tx({"op": "prop.update", "database_id": i, "id": k, "set": {"config": {"restrict": "hidden"}}})
    owner.req("POST", f"/pages/{r}/discussions", json={"id": new_id(), "anchor": {"prop": "pay"}, "body": [{"t": "text", "v": "暗号留言"}]})
    owner.tx({"op": "page.props", "id": r, "set": {"memo": "公开的"}})
    owner.tx({"op": "page.move", "id": r, "db_id": b})
    owner.tx({"op": "page.props", "id": r, "set": {"pay2": "暗号九百"}})
    seen = lambda u: "".join(u.http.get(f"/api{x}").text for x in (f"/pages/{r}", f"/pages/{r}/activity", f"/databases/{a}/activity", f"/databases/{b}/activity", f"/pages/{r}/discussions", f"/databases/{b}/comment-counts"))  # noqa: E731
    assert "公开的" in seen(ann) and "暗号" not in seen(ann) and "暗号九百" in seen(owner) and "暗号留言" in seen(owner)
    assert ann.get(f"/pages/{r}")["open_comments"] == 0 and owner.get(f"/pages/{r}")["open_comments"] == 1
    assert [x["data"] for x in owner.get(f"/databases/{b}/activity")["items"] if x["type"] == "props"] == [{"pay2": [None, "暗号九百"]}]
    # 变成普通页面、原来的表彻底删除之后也一样
    owner.tx({"op": "page.move", "id": r, "db_id": None, "parent_id": None, "teamspace_id": ts})
    assert "暗号" not in seen(ann)
    for i in (a, b):
        owner.tx({"op": "page.trash", "id": i})
        owner.tx({"op": "page.purge", "id": i})
    ann_sees = ann.http.get(f"/api/pages/{r}/activity").text + ann.http.get(f"/api/pages/{r}/discussions").text
    owner.req("PUT", f"/pages/{r}/share", json={"principal": "workspace", "role": "content"})
    assert owner.get(f"/pages/{r}")["role"] == "full" and "暗号" in owner.http.get(f"/api/pages/{r}/activity").text
    assert ann.get(f"/pages/{r}")["role"] in ("edit", "full") or "暗号" not in ann_sees


def test_column_limits_pairing(owner):
    """后来才打开双向关联，另一边也跟着隐藏；改不了对面时不许只藏一边。模板、按钮写只读的双向关联照常能用。"""
    ann, bob = owner.invite("pair-ann"), owner.invite("pair-bob")
    ts = owner.boot()["teamspaces"][0]["id"]
    a = owner.database("甲", [{"id": "btn", "name": "关联", "type": "button", "config": {"actions": []}}], teamspace_id=ts)
    b = owner.database("乙", teamspace_id=ts)
    for i in (a, b):
        owner.req("PUT", f"/pages/{i}/share", json={"principal": "workspace", "role": "content"})
        owner.req("PUT", f"/pages/{i}/inherit", json={"inherit": False})
    rb = row(owner, b, "乙一")
    owner.tx({"op": "prop.create", "database_id": a, "id": "x", "name": "乙们", "type": "relation", "config": {"database_id": b}})
    limit = lambda u, m, expect=200: u.tx({"op": "prop.update", "database_id": a, "id": "x", "set": {"config": {"restrict": m}}}, expect=expect)  # noqa: E731
    limit(owner, "hidden")
    owner.tx({"op": "prop.create", "database_id": b, "id": "y", "name": "甲们", "type": "relation", "config": {"database_id": a, "mirror_id": "x"}},
             {"op": "prop.update", "database_id": a, "id": "x", "set": {"config": {"mirror_id": "y"}}})
    ra = row(owner, a, "甲一", x=[rb])
    assert owner.get(f"/pages/{rb}")["page"]["props"] == {"y": [ra]} and ra not in ann.http.get(f"/api/pages/{rb}").text
    limit(owner, None)
    owner.req("PUT", f"/pages/{a}/share", json={"principal": f"user:{bob.id}", "role": "edit"})
    assert "mirror_forbidden" in str(limit(bob, "hidden", 403))
    tpl = row(owner, a, "模板", x=[rb])
    owner.tx({"op": "page.update", "id": tpl, "set": {"is_template": True}},
             {"op": "prop.update", "database_id": a, "id": "btn", "set": {"config": {"actions": [{"type": "set_props", "set": {"x": [rb]}}]}}})
    for mode in ("locked", "hidden"):
        limit(owner, mode)
        ann.tx({"op": "page.create", "id": (n := new_id()), "db_id": a, "title": "照模板", "template_id": tpl})
        assert owner.get(f"/pages/{n}")["page"]["props"] == {"x": [rb]} and n in owner.get(f"/pages/{rb}")["page"]["props"]["y"]
        m = row(ann, a, "按一下")
        assert "error" not in ann.req("POST", "/buttons/run", json={"page_id": m, "prop_id": "btn"})
        assert m in owner.get(f"/pages/{rb}")["page"]["props"]["y"]
        ann.tx({"op": "page.props", "id": rb, "set": {"y": []}}, expect=403 if mode == "locked" else 400)


def test_hidden_columns_in_public_form(owner):
    """没挑过题目的公开表单不会自动带上受限的列；明确选进去的保留。"""
    d = owner.database("报名", [{"id": "lv", "name": "暗号等级", "type": "select", "config": {"options": [{"id": "o", "name": "暗号选项"}]}}])
    owner.tx({"op": "view.create", "id": (v := new_id()), "database_id": d, "name": "表单", "type": "form", "config": {"public": True}})
    form = lambda: owner.http.get(f"/api/forms/{v}").text  # noqa: E731
    assert "暗号选项" in form()
    owner.tx({"op": "prop.update", "database_id": d, "id": "lv", "set": {"config": {"restrict": "hidden"}}})
    assert "暗号" not in form()
    owner.tx({"op": "view.update", "id": v, "set": {"config": {"questions": [{"id": "title"}, {"id": "lv"}]}}})
    assert "暗号选项" in form()


def test_request_access(owner, member, outsider):
    """申请访问：通知到能管理的人；页面在不在、有没有权限，回应都一样。"""
    def asks(u):
        return [n for n in u.get(f"/workspaces/{owner.ws}/inbox")["items"] if n["type"] == "access" and n["page_id"] == p]
    p = owner.page("机密计划")
    member.get(f"/pages/{p}", 404)
    ghost = "0" * len(p)
    assert member.req("POST", f"/pages/{ghost}/request-access", json={}) == member.req("POST", f"/pages/{p}/request-access", json={"message": "要核对数字"}) == {"ok": True}
    [n] = asks(owner)
    assert n["actor_id"] == member.id and n["data"]["text"] == "要核对数字" and n["page_title"] == "机密计划" and n["granted"] is False
    member.req("POST", f"/pages/{p}/request-access", json={"message": "再催一次"})
    assert len(asks(owner)) == 1  # 一天只提醒一次
    outsider.req("POST", f"/pages/{p}/request-access", json={})
    assert len(asks(owner)) == 1  # 不在工作区里的人，申请不会送达
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{member.id}", "role": "view"})
    assert asks(owner)[0]["granted"] is True and member.get(f"/pages/{p}")["role"] == "view"
    # 页面主人不在时，由直接有完全访问的人处理；没有权限的成员收不到
    q = member.page("成员的私人页")
    other = owner.invite("askother")
    other.req("POST", f"/pages/{q}/request-access", json={})
    p = q
    assert len(asks(member)) == 1 and not asks(owner)
    for _ in range(19):
        other.req("POST", f"/pages/{ghost}/request-access", json={})
    other.req("POST", f"/pages/{ghost}/request-access", 429, json={})
