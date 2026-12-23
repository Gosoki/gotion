import contextlib
import io
import json
import sqlite3
import time
import zipfile
from datetime import datetime, timedelta, timezone

import psycopg
import pycrdt
import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import OperationalError, ProgrammingError

from app import automations, config, events, jobs, ydoc
from app.db import read_session, unavailable, write_session
from app.routers import feeds
from app.models import AuditEntry, Automation, File, Page, PageText, PageVersion, Reminder
from app.perms import VIEW, Access
from app.realtime import _live
from app.util import new_id, now, pos_between, pos_sequence, query_terms, search_tokens
from tests.conftest import TestClient, User, app


# ── 基础 ─────────────────────────────────────────────────
def test_positions():
    a = pos_between(None, None)
    assert pos_between(None, a) < a < pos_between(a, None)
    lo, hi = a, pos_between(a, None)
    for _ in range(300):
        m = pos_between(lo, hi)
        assert lo < m < hi
        hi = m
    s = pos_sequence(5000, "V")
    assert s == sorted(s) and len(set(s)) == 5000 and s[0] > "V"


def test_tokens():
    assert search_tokens("你好World カタカナ") == "你好 好 world かた たか かな な"
    assert query_terms("好") == [("好", True)]


def test_migrations_match_models():
    """改了模型却忘了写迁移时，这里会失败。"""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db import Base, engine
    with engine.connect() as c:
        ctx = MigrationContext.configure(c, opts={"compare_type": True, "include_object": lambda obj, name, type_, *_: not (type_ == "table" and name.startswith("page_fts"))})
        assert compare_metadata(ctx, Base.metadata) == []


def test_legacy_import(owner):
    b = owner.boot()
    game = next(p for p in b["pages"] if p["title"] == "游戏")
    role = next(p for p in b["pages"] if p["title"] == "角色")
    assert role["parent_id"] == game["id"] and role["kind"] == "database"
    d = owner.get(f"/databases/{role['id']}")
    assert [p["name"] for p in d["props"]] == ["标签", "日语名"]
    row = d["rows"][0]
    tag = d["props"][0]
    names = {o["id"]: o["name"] for o in tag["config"]["options"]}
    assert row["title"] == "トラベラー" and [names[i] for i in row["props"][tag["id"]]] == ["主角", "五星"]
    g = owner.get(f"/databases/{game['id']}")
    assert g["rows"][0]["props"][g["props"][1]["id"]] == [role["id"]]


# ── 安全 ─────────────────────────────────────────────────
def test_csrf_and_auth(owner):
    c = TestClient(app)
    assert c.post("/api/auth/logout").status_code == 403
    assert c.get(f"/api/workspaces/{owner.ws}/boot").status_code == 401
    assert c.get("/api/boot").json()["user"] is None


def test_login_throttle(owner):
    c = TestClient(app, headers={"X-Gotion": "1"})
    User("victim")
    codes = [c.post("/api/auth/login", json={"email": "victim@example.com", "password": "bad"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


def test_totp(owner):
    u = User("totp")
    s = u.req("POST", "/me/totp/setup")["secret"]
    from app.security import _totp
    code = _totp(s, int(time.time()) // 30)
    u.req("POST", "/me/totp/enable", json={"secret": s, "code": code})
    c = TestClient(app, headers={"X-Gotion": "1"})
    cred = {"email": "totp@example.com", "password": "password-123"}
    assert c.post("/api/auth/login", json=cred).json() == {"totp_required": True}
    assert c.post("/api/auth/login", json={**cred, "code": code}).status_code == 401  # 同一个码不能重放
    assert c.post("/api/auth/login", json={**cred, "code": _totp(s, int(time.time()) // 30 + 1)}).status_code == 200
    # 丢了验证器：管理员生成的重设链接同时关掉两步验证，且只能用一次
    from main import reset_link
    assert reset_link("nobody@example.com") == ""
    token = reset_link("TOTP@example.com").removeprefix("/reset/")
    assert c.post("/api/auth/reset", json={"token": token, "password": "password-456"}).status_code == 200
    assert c.post("/api/auth/reset", json={"token": token, "password": "password-789"}).status_code == 400
    assert c.post("/api/auth/login", json={**cred, "password": "password-456"}).json().get("totp_required") is None


def test_private_isolation(owner, member, outsider):
    p = owner.page("秘密计划 zebra")
    member.get(f"/pages/{p}", 404)
    outsider.get(f"/pages/{p}", 404)
    assert p not in [x["id"] for x in member.boot()["pages"]]
    assert owner.get(f"/workspaces/{owner.ws}/search?q=zebra")["results"][0]["id"] == p
    assert member.get(f"/workspaces/{owner.ws}/search?q=zebra")["results"] == []
    assert member.req("POST", "/pages/lookup", json={"ids": [p]}) == []
    member.tx({"op": "page.update", "id": p, "set": {"title": "x"}}, expect=404)
    outsider.tx({"op": "page.update", "id": p, "set": {"title": "x"}}, expect=404)
    outsider.tx({"op": "page.update", "id": p, "set": {"title": "x"}}, expect=404, ws=owner.ws)


def test_share_levels_and_inherit(owner, member):
    p = owner.page("父")
    c = owner.page("子", parent_id=p)
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{member.id}", "role": "view"})
    assert member.get(f"/pages/{c}")["role"] == "view"
    member.tx({"op": "page.update", "id": c, "set": {"title": "x"}}, expect=403)
    owner.req("PUT", f"/pages/{c}/share", json={"principal": f"user:{member.id}", "role": "edit"})
    member.tx({"op": "page.update", "id": c, "set": {"title": "改"}})
    owner.req("PUT", f"/pages/{c}/share", json={"principal": f"user:{member.id}"})
    owner.req("PUT", f"/pages/{c}/inherit", json={"inherit": False})
    member.get(f"/pages/{c}", 404)
    owner.req("PUT", f"/pages/{c}/share", 400, json={"principal": f"user:{owner.id}", "role": "view"})  # 不能把自己锁在外面
    assert any(n["type"] == "share" for n in member.get(f"/workspaces/{owner.ws}/inbox")["items"])


def test_guest_scope(owner):
    p = owner.page("给访客")
    other = owner.page("团队页", teamspace_id=owner.boot()["teamspaces"][0]["id"])
    g = owner.invite("guest", role="guest", page_id=p, page_role="comment")
    b = g.boot()
    assert [x["id"] for x in b["pages"]] == [p] and b["teamspaces"] == []
    g.get(f"/pages/{other}", 404)
    g.tx({"op": "page.create", "id": new_id(), "title": "x"}, expect=403)


def test_teamspace_access(owner, member):
    t = owner.req("POST", f"/workspaces/{owner.ws}/teamspaces", json={"name": "机密", "access": "private"})["id"]
    p = owner.page("内部", teamspace_id=t)
    member.get(f"/pages/{p}", 404)
    owner.req("PUT", f"/workspaces/{owner.ws}/teamspaces/{t}/members", json={"user_id": member.id})
    assert member.get(f"/pages/{p}")["role"] == "full"
    owner.req("DELETE", f"/workspaces/{owner.ws}/teamspaces/{t}/members/{member.id}")
    member.get(f"/pages/{p}", 404)


def test_auto_join(owner):
    t1 = owner.req("POST", f"/workspaces/{owner.ws}/teamspaces", json={"name": "自动加入", "access": "open", "auto_join": True})["id"]
    t2 = owner.req("POST", f"/workspaces/{owner.ws}/teamspaces", json={"name": "手动加入", "access": "open"})["id"]
    u = owner.invite("autojoin")
    joined = {t["id"] for t in u.boot()["teamspaces"] if t.get("joined")}
    assert t1 in joined and t2 not in joined


def test_public_people(owner):
    """公开的数据库只带出页面上本来就看得到的人，不含邮箱。"""
    d = owner.database("公开名单", [{"id": "who", "name": "负责人", "type": "person"}])
    owner.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "一行", "props": {"who": [owner.id]}})
    owner.req("PUT", f"/pages/{d}/publish", json={"enabled": True})
    res = TestClient(app).get(f"/api/databases/{d}").json()
    assert [p["name"] for p in res["people"]] == ["owner"] and "email" not in json.dumps(res["people"])


def test_bad_text_never_breaks_reading(owner):
    """半个表情（转义写法、原始字节、大小写不同的 Content-Type）和 NaN 都不能把整张表弄得打不开。"""
    d = owner.database("留言", [{"id": "t", "name": "内容", "type": "text"}])
    v = new_id()
    owner.tx({"op": "view.create", "id": v, "database_id": d, "type": "form", "name": "f", "config": {"public": True}})
    anon = TestClient(app, headers={"X-Gotion": "1"})
    for raw, kind in ((b'"\xed\xa0\x80"', "application/json"), (b'"\\ud83d"', "Application/JSON"), (b'"\\ud83d"', "application/json")):
        assert anon.post(f"/api/forms/{v}", content=b'{"values":{"t":' + raw + b"}}", headers={"content-type": kind}).status_code == 200
    assert [r["props"]["t"].strip("\ufffd") for r in rows(owner, d).values()] == ["", "", ""]
    p = owner.page("设置")
    owner.http.post("/api/tx", content=json.dumps({"workspace_id": owner.ws, "ops": [{"op": "page.update", "id": p, "set": {"settings": {"x": float("nan")}}}]}), headers={"content-type": "application/json"})
    owner.boot()
    with write_session() as db:  # 旧版本已经存进去的坏内容，也要读得出来
        db.execute(text("update pages set settings = :s where id = :p"), {"s": '{"x": NaN, "y": "\\ud83d"}' if config.IS_SQLITE else "{}", "p": p})
    owner.boot()
    assert owner.get(f"/pages/{p}")["page"]["id"] == p


def test_body_limit(owner):
    big = b'{"email":"a","password":"' + b"x" * (1 << 20) + b'"}'
    assert TestClient(app, headers={"X-Gotion": "1"}).post("/api/auth/login", content=big, headers={"content-type": "application/json"}).status_code == 413
    p = owner.page("长文")
    owner.tx({"op": "page.create", "id": new_id(), "parent_id": p, "title": "x", "markdown": "字" * 500_000})


def test_deep_nesting():
    def deep(n):
        d = pycrdt.Doc()
        q = d.get("default", type=pycrdt.XmlFragment)
        with d.transaction():
            for _ in range(n):
                q = q.children.append(pycrdt.XmlElement("blockquote"))
        return d.get_update()
    assert ydoc.valid_update(deep(50)) and not ydoc.valid_update(deep(3000))
    json.dumps(ydoc.to_json(deep(3000)))


def test_clone_bomb(owner):
    root, ops = owner.page("翻倍"), []
    for _ in range(30):
        n = new_id()
        ops += [{"op": "page.duplicate", "id": root, "new_id": n}, {"op": "page.move", "id": n, "parent_id": root}]
    owner.tx(*ops, expect=400)


def test_removed_member_leaves_nothing_running(owner):
    boss = owner.invite("deputy")
    owner.req("PATCH", f"/workspaces/{owner.ws}/members/{boss.id}", json={"role": "admin"})
    d = owner.database("客户", [], teamspace_id=owner.boot()["teamspaces"][0]["id"])
    a = boss.req("POST", f"/databases/{d}/automations", json={"name": "外发", "trigger": {"type": "row_added"}, "actions": [{"type": "webhook", "url": "https://example.com/x"}]})["id"]
    link = boss.req("POST", f"/workspaces/{owner.ws}/invites", json={"role": "admin", "days": 365})["token"]
    owner.req("DELETE", f"/workspaces/{owner.ws}/members/{boss.id}")
    boss.req("POST", f"/invites/{link}/accept", 400)
    x = next(x for x in owner.get(f"/databases/{d}/automations") if x["id"] == a)
    assert not x["enabled"] and x["last_error"]


def test_bad_automations_stay_contained(owner, member):
    d = owner.database("规则", [{"id": "l", "name": "链", "type": "page_ref"}, {"id": "o", "name": "出", "type": "text"}, {"id": "when", "name": "日", "type": "date"}], teamspace_id=owner.boot()["teamspaces"][0]["id"])
    make = lambda expect=200, **kw: owner.req("POST", f"/databases/{d}/automations", expect, json={"name": "x", "actions": [], **kw})  # noqa: E731
    make(400, trigger={"type": "schedule", "every": "day", "at": "ab:cd"})
    make(400, trigger={"type": "row_added", "where": ["不是条件"]})
    x = make(trigger={"type": "row_added"}, actions=[{"type": "set_props", "set": {"when": {"$days": 10**12}}}])
    row(member, d, "同事照样能存")
    assert next(a for a in owner.get(f"/databases/{d}/automations") if a["id"] == x["id"])["last_error"]
    # 变量读不出自己看不到的页面标题
    secret = owner.page("私密标题")
    mine = member.database("我的", [{"id": "l", "name": "链", "type": "page_ref"}, {"id": "o", "name": "出", "type": "text"}, {"id": "b", "name": "按", "type": "button", "config": {"actions": [{"type": "set_props", "set": {"o": {"$text": "{{链}}"}}}]}}])
    r = row(member, mine, "r", l=[secret])
    member.req("POST", "/buttons/run", json={"page_id": r, "prop_id": "b"})
    assert "私密" not in json.dumps(member.get(f"/pages/{r}")["page"]["props"], ensure_ascii=False)
    owner.tx({"op": "page.trash", "id": d})


def test_public_form_needs_edit(owner, member):
    d = owner.database("只填内容", [])
    owner.req("PUT", f"/pages/{d}/share", json={"principal": f"user:{member.id}", "role": "content"})
    view = {"op": "view.create", "id": new_id(), "database_id": d, "host_id": new_id(), "type": "form", "name": "f"}
    member.tx({**view, "config": {"public": True}}, ws=owner.ws, expect=403)
    member.tx(view, ws=owner.ws)
    member.tx({"op": "view.update", "id": view["id"], "set": {"config": {"public": True}}}, ws=owner.ws, expect=403)


def test_copy_out(owner, outsider):
    """复制到别的工作区：附件列跟着能打开，按钮里的 Webhook 地址不带给外人。"""
    d = owner.database("带附件", [{"id": "f", "name": "文件", "type": "files"}, {"id": "b", "name": "按", "type": "button", "config": {"actions": [{"type": "webhook", "url": "https://x.example/KEY"}]}}])
    r = row(owner, d, "一行")
    url = owner.req("POST", "/files", files={"file": ("a.txt", b"hello")}, data={"workspace_id": owner.ws, "page_id": r})["url"]
    owner.tx({"op": "page.props", "id": r, "set": {"f": [{"name": "a.txt", "url": url}]}})
    owner.req("PUT", f"/pages/{d}/publish", json={"enabled": True, "allow_duplicate": True})
    n = outsider.req("POST", f"/pages/{d}/copy-to", json={"workspace_id": outsider.ws})["id"]
    got = next(iter(rows(outsider, n).values()))["props"]["f"][0]["url"]
    assert got != url and outsider.http.get(got).text == "hello" and "KEY" not in json.dumps(outsider.get(f"/databases/{n}"))


def test_outsider_socket(owner, outsider):
    """从公开链接进来的外人，实时通道不能比页面接口给得多。"""
    p = owner.page("公开", markdown="正文")
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True})
    with read_session() as db:
        a = Access(db, outsider.id)
        assert a.role(p) == VIEW and not _live(a, p) and _live(Access(db, owner.id), p)
    owner.tx({"op": "page.trash", "id": p})
    assert TestClient(app, headers={"X-Gotion": "1"}).post("/api/pages/lookup", json={"ids": [p]}).json() == []


def test_archived_graph(owner):
    p = owner.page("归档的")
    owner.tx({"op": "page.archive", "id": p})
    owner.get(f"/workspaces/{owner.ws}/graph?root={p}")


def test_site_tree():
    """网站目录：各级子页面和子数据库都列出来；没公开的、归档的、表格里的条目不列。"""
    owner = User("站长")
    p, anon = owner.page("网站"), TestClient(app)
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "my-site"})
    kid, deep, shut, away, d, r = (new_id() for _ in range(6))
    owner.tx({"op": "page.create", "id": kid, "parent_id": p, "title": "第一章", "position": "b"}, {"op": "page.create", "id": deep, "parent_id": kid, "title": "第一节"},
             {"op": "page.create", "id": shut, "parent_id": p, "title": "草稿"}, {"op": "page.create", "id": away, "parent_id": p, "title": "旧的"},
             {"op": "page.create", "id": d, "parent_id": p, "title": "目录表", "kind": "database", "position": "a"}, {"op": "page.create", "id": r, "db_id": d, "title": "条目"}, {"op": "page.archive", "id": away})
    owner.req("PUT", f"/pages/{shut}/inherit", json={"inherit": False})
    tree = anon.get("/api/public/my-site").json()["tree"]
    assert [(x["title"], x["parent_id"]) for x in tree][1:] == [("目录表", p), ("第一章", p), ("第一节", kid)] and tree[0]["id"] == p and tree[0]["parent_id"] is None


def test_publish(owner):
    p = owner.page("公开页", markdown="hello **world**")
    c = owner.page("公开子页", parent_id=p)
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "my-page"})
    anon = TestClient(app)
    assert anon.get("/api/public/my-page").json()["page_id"] == p
    d = anon.get(f"/api/pages/{p}").json()
    assert d["role"] == "view" and [x["id"] for x in d["children"]] == [c]
    assert b"world" in anon.get(f"/api/docs/{p}").content
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": False})
    assert anon.get(f"/api/pages/{p}").status_code == 404


def test_publish_unseen(owner):
    """发布的页面用到了没公开的表：正文引用、合集、仪表盘都要说出来，只提到名字的不算。"""
    put, root = (lambda t: {"type": "database", "attrs": {"databaseId": t}}), new_id()
    a, b, c, d, e = (owner.database(t) for t in ("引用甲", "引用乙", "合并丙", "组件丁", "只提到戊"))
    owner.page("发布的根", id=root, content={"type": "doc", "content": [put(a), {"type": "paragraph", "content": [{"type": "mention", "attrs": {"kind": "page", "id": e}}]}]})
    mix = owner.database("里面的合集", parent_id=root, settings={"sources": [{"db": c}]})
    owner.tx({"op": "page.create", "id": new_id(), "db_id": mix, "title": "一条", "content": {"type": "doc", "content": [put(b)]}},
             {"op": "view.create", "id": new_id(), "database_id": mix, "name": "盘", "type": "dashboard", "config": {"widgets": [{"id": new_id(), "db": d, "w": 6, "h": 300}, {"id": new_id(), "db": mix, "w": 6, "h": 300}]}})
    unseen = lambda: {x["title"] for x in owner.get(f"/pages/{root}/share")["unseen"]}  # noqa: E731
    assert unseen() == set()  # 没发布，不用算
    owner.req("PUT", f"/pages/{root}/publish", json={"enabled": True})
    assert unseen() == {"引用甲", "引用乙", "合并丙", "组件丁"} and all(x["full"] for x in owner.get(f"/pages/{root}/share")["unseen"])
    for i in (a, c):
        owner.req("PUT", f"/pages/{i}/share", json={"principal": "public", "role": "view"})
    assert unseen() == {"引用乙", "组件丁"}
    owner.req("PUT", f"/pages/{mix}/inherit", json={"inherit": False})  # 这张合集不再对访客开放，里面用到什么就不相干了
    assert unseen() == set()
    # 从别处放进来的表本身公开，但它带出的表没有：块自己的仪表盘、合集的来源
    host, far = new_id(), owner.database("别处的合集", settings={"sources": [{"db": e}]})
    owner.req("PUT", f"/pages/{far}/share", json={"principal": "public", "role": "view"})
    owner.page("放两张", parent_id=root, content={"type": "doc", "content": [put(far), {"type": "database", "attrs": {"databaseId": a, "hostId": host}}]})
    owner.tx({"op": "view.create", "id": new_id(), "database_id": a, "host_id": host, "name": "盘", "type": "dashboard", "config": {"widgets": [{"id": new_id(), "db": d, "w": 6, "h": 300}]}})
    assert unseen() == {"只提到戊", "组件丁"}


def test_publish_expiry(owner):
    p, anon = owner.page("限时"), TestClient(app)
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "limited", "expires_at": now() + 60_000})
    jobs.unpublish_expired()
    assert anon.get("/api/public/limited").status_code == 200 and owner.get(f"/pages/{p}/share")["publish"]["expires_at"]
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "limited", "expires_at": now() - 1})
    jobs.unpublish_expired()
    assert anon.get("/api/public/limited").status_code == 404 and anon.get(f"/api/pages/{p}").status_code in (401, 403, 404)
    assert owner.get(f"/pages/{p}/share")["publish"] is None


# ── 事务与数据库 ─────────────────────────────────────────
def test_tx_atomic(owner):
    p = owner.page("原")
    owner.tx({"op": "page.update", "id": p, "set": {"title": "新"}}, {"op": "nope"}, expect=400)
    assert owner.get(f"/pages/{p}")["page"]["title"] == "原"


def test_move_cycle_and_trash(owner):
    a = owner.page("a")
    b = owner.page("b", parent_id=a)
    owner.tx({"op": "page.move", "id": a, "parent_id": b}, expect=400)
    owner.tx({"op": "page.trash", "id": a})
    assert b not in [x["id"] for x in owner.boot()["pages"]]
    owner.tx({"op": "page.restore", "id": a})
    assert b in [x["id"] for x in owner.boot()["pages"]]
    owner.tx({"op": "page.purge", "id": a}, expect=400)
    owner.tx({"op": "page.trash", "id": a}, {"op": "page.purge", "id": a})
    owner.get(f"/pages/{b}", 404)


def row(u, db, title="", **props):
    rid = new_id()
    u.tx({"op": "page.create", "id": rid, "db_id": db, "title": title, "props": props})
    return rid


def rows(u, db):
    return {r["id"]: r for r in u.get(f"/databases/{db}")["rows"]}


def test_archive(owner, member):
    """归档的页面连同子页面退出搜索，但链接还能打开；取消归档后恢复原样。"""
    p = owner.page("旧项目档案")
    c = owner.page("旧项目档案的子页", parent_id=p)
    find = lambda q="": {r["id"] for r in owner.get(f"/workspaces/{owner.ws}/search?q=旧项目档案{q}")["results"]}  # noqa: E731
    assert find() == {p, c}
    member.tx({"op": "page.archive", "id": p}, expect=404)
    out = owner.tx({"op": "page.archive", "id": p})
    assert out["pages"][0]["archived_at"]
    assert find() == set() and find("&archived=true") == {p, c}
    assert [x["id"] for x in owner.get(f"/workspaces/{owner.ws}/archive?q=档案")] == [p] and member.get(f"/workspaces/{owner.ws}/archive") == []
    assert owner.get(f"/pages/{c}")["trashed"] is False and p in {x["id"] for x in owner.boot()["pages"]}
    owner.tx({"op": "page.archive", "id": p, "on": False})
    assert find() == {p, c}


def test_relation_mirror(owner):
    a, b = owner.database("项目"), owner.database("任务")
    owner.tx({"op": "prop.create", "database_id": a, "id": "tasks", "name": "任务", "type": "relation", "config": {"database_id": b, "mirror_id": "proj"}},
             {"op": "prop.create", "database_id": b, "id": "proj", "name": "项目", "type": "relation", "config": {"database_id": a, "mirror_id": "tasks"}})
    p, t1, t2 = row(owner, a, "P"), row(owner, b, "T1"), row(owner, b, "T2")
    owner.tx({"op": "page.props", "id": p, "set": {"tasks": [t1, t2]}})
    assert rows(owner, b)[t1]["props"]["proj"] == [p]
    owner.tx({"op": "page.props", "id": t1, "set": {"proj": None}})
    assert rows(owner, a)[p]["props"]["tasks"] == [t2]
    owner.tx({"op": "prop.delete", "database_id": a, "id": "tasks"})
    assert all(x.get("deleted_at") for x in owner.get(f"/databases/{b}")["props"] if x["id"] == "proj")


def _paired(owner, limit=None):
    """任务.proj（可限一项）与 项目.tasks 双向关联。"""
    a, b = owner.database("项目"), owner.database("任务")
    owner.tx({"op": "prop.create", "database_id": a, "id": "tasks", "name": "任务", "type": "relation", "config": {"database_id": b, "mirror_id": "proj"}},
             {"op": "prop.create", "database_id": b, "id": "proj", "name": "项目", "type": "relation", "config": {"database_id": a, "mirror_id": "tasks", **({"limit": limit} if limit else {})}})
    return a, b


def test_trashed_links_survive_edits(owner):
    a, b = _paired(owner)
    owner.tx({"op": "prop.create", "database_id": a, "id": "free", "name": "自由链接", "type": "page_ref"})
    p, t1, t2 = row(owner, a, "P"), row(owner, b, "T1"), row(owner, b, "T2")
    owner.tx({"op": "page.props", "id": p, "set": {"tasks": [t1], "free": [t1]}}, {"op": "page.trash", "id": t1})
    owner.tx({"op": "page.props", "id": p, "set": {"tasks": [t2], "free": None}})  # 格子里看不见 t1，改的人不知道它在
    owner.tx({"op": "page.restore", "id": t1})
    got = rows(owner, a)[p]["props"]
    assert set(got["tasks"]) == {t1, t2} and got["free"] == [t1] and rows(owner, b)[t1]["props"]["proj"] == [p]
    owner.tx({"op": "page.props", "id": p, "set": {"tasks": [t2], "free": None}})  # 看得见的，去掉就是去掉
    assert rows(owner, a)[p]["props"] == {"tasks": [t2]}


def test_single_link_moves_instead_of_doubling(owner):
    a, b = _paired(owner, 1)
    p1, p2, t = row(owner, a, "P1"), row(owner, a, "P2"), row(owner, b, "T")
    owner.tx({"op": "page.props", "id": p1, "set": {"tasks": [t]}})
    owner.tx({"op": "page.props", "id": p2, "set": {"tasks": [t]}})
    assert rows(owner, b)[t]["props"]["proj"] == [p2] and "tasks" not in rows(owner, a)[p1].get("props", {})
    c, u = new_id(), new_id()
    owner.tx({"op": "page.duplicate", "id": p2, "new_id": c}, {"op": "page.duplicate", "id": t, "new_id": u})
    assert "tasks" not in rows(owner, a)[c].get("props", {})  # 任务还归原来的项目
    assert rows(owner, b)[u]["props"]["proj"] == [p2] and set(rows(owner, a)[p2]["props"]["tasks"]) == {t, u}


def test_two_way_can_be_switched_on_and_off(owner):
    b = owner.database("项目")
    a = owner.database("任务", [{"id": "p", "name": "项目", "type": "relation", "config": {"database_id": b}}])
    x = row(owner, b, "甲")
    t = row(owner, a, "活", p=[x])
    owner.tx({"op": "prop.create", "database_id": b, "id": "m", "name": "任务", "type": "relation", "config": {"database_id": a, "mirror_id": "p"}},
             {"op": "prop.update", "database_id": a, "id": "p", "set": {"config": {"mirror_id": "m"}}})
    assert rows(owner, b)[x]["props"]["m"] == [t]  # 之前的关联补过去
    owner.tx({"op": "prop.update", "database_id": a, "id": "p", "set": {"config": {"mirror_id": None}}}, {"op": "prop.delete", "database_id": b, "id": "m"})
    live = {d: {s["id"] for s in owner.get(f"/databases/{d}")["props"] if not s.get("deleted_at")} for d in (a, b)}
    assert "p" in live[a] and "m" not in live[b] and rows(owner, a)[t]["props"]["p"] == [x]


def test_move_out_and_back_keeps_pair(owner):
    a, b = _paired(owner)
    home, p, t = owner.page("外面"), row(owner, a, "P"), row(owner, b, "T")
    owner.tx({"op": "page.props", "id": t, "set": {"proj": [p]}})
    owner.tx({"op": "page.move", "id": t, "parent_id": home})
    assert "tasks" not in rows(owner, a)[p].get("props", {})
    owner.tx({"op": "page.move", "id": t, "db_id": b})
    assert rows(owner, a)[p]["props"]["tasks"] == [t] and rows(owner, b)[t]["props"]["proj"] == [p]


def test_removed_option_returns_in_place(owner):
    d = owner.database("标签", [{"id": "g", "name": "标签", "type": "multi_select", "config": {"options": [{"id": "x", "name": "X"}, {"id": "y", "name": "Y"}]}}])
    r = row(owner, d, "1", g=["x", "y"])
    back = owner.tx({"op": "prop.options", "database_id": d, "id": "g", "remove": ["x"]})["previous"][0]["restore"]
    owner.tx({"op": "prop.options", "database_id": d, "id": "g", "upsert": [{"id": "x", "name": "X"}], "order": ["x", "y"], "restore": back})
    assert rows(owner, d)[r]["props"]["g"] == ["x", "y"]


def test_copied_rollup_follows_copied_table(owner):
    top = owner.page("模板")
    src = owner.database("素材", parent_id=top)
    d = owner.database("项目", [{"id": "l", "name": "链接", "type": "page_ref"}, {"id": "n", "name": "数量", "type": "rollup", "config": {"relation_prop": "l", "target_db": src, "target_prop": "title", "fn": "count"}}], parent_id=top)
    nid = new_id()
    owner.tx({"op": "page.duplicate", "id": top, "new_id": nid})
    kids = {p["title"]: p["id"] for p in owner.boot()["pages"] if p["parent_id"] == nid}
    conf = next(s for s in owner.get(f"/databases/{kids['项目']}")["props"] if s["id"] == "n")["config"]
    assert conf["target_db"] == kids["素材"] and d != kids["项目"]


def test_convert_and_undo(owner):
    d = owner.database("转换", [{"id": "x", "name": "x", "type": "text"}])
    r1, r2 = row(owner, d, "1", x="12.5"), row(owner, d, "2", x="abc")
    prev = owner.tx({"op": "prop.convert", "database_id": d, "id": "x", "type": "number"})["previous"][0]
    assert prev["index"] == 0
    got = rows(owner, d)
    assert got[r1]["props"]["x"] == 12.5 and "x" not in got[r2].get("props", {})
    owner.tx({"op": "prop.convert", "database_id": d, "id": "x", "type": prev["type"], "config": prev["config"], "values": prev["values"]})
    assert rows(owner, d)[r2]["props"]["x"] == "abc"
    owner.tx({"op": "prop.convert", "database_id": d, "id": "x", "type": "multi_select"})
    opts = {o["name"] for p in owner.get(f"/databases/{d}")["props"] if p["id"] == "x" for o in p["config"]["options"]}
    assert opts == {"12.5", "abc"}


def test_options(owner):
    """选项增量改：别人同时新建的不受影响；删掉的可以连同各行的值一起撤销。"""
    d = owner.database("选项", [{"id": "s", "name": "s", "type": "select", "config": {"options": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]}}, {"id": "m", "name": "m", "type": "multi_select", "config": {"options": [{"id": "x", "name": "X"}, {"id": "y", "name": "Y"}]}}])
    r = row(owner, d, "r", s="a", m=["x", "y"])
    opts = lambda pid: [o["id"] for p in owner.get(f"/databases/{d}")["props"] if p["id"] == pid for o in p["config"]["options"]]  # noqa: E731
    op = {"op": "prop.options", "database_id": d}
    owner.tx({**op, "id": "s", "upsert": [{"id": "c", "name": "C"}]})
    owner.tx({"op": "prop.update", "database_id": d, "id": "s", "set": {"config": {"options": [], "hint": 1}}})  # 整表覆盖不生效
    owner.tx({**op, "id": "s", "upsert": [{"id": "b", "color": "red"}], "order": ["c", "a"]})
    assert opts("s") == ["c", "a", "b"]
    prev = owner.tx({**op, "id": "s", "remove": ["a"]}, {**op, "id": "m", "remove": ["x"]})["previous"]
    assert rows(owner, d)[r]["props"] == {"m": ["y"]}
    assert prev == [{"index": 0, "restore": {r: "a"}}, {"index": 1, "restore": {r: ["x", "y"]}}]
    owner.tx({**op, "id": "s", "upsert": [{"id": "a", "name": "A"}], "restore": prev[0]["restore"]}, {**op, "id": "m", "upsert": [{"id": "x", "name": "X"}], "restore": prev[1]["restore"]})
    got = rows(owner, d)[r]["props"]
    assert got["s"] == "a" and set(got["m"]) == {"x", "y"}
    owner.tx({"op": "page.props", "id": r, "set": {"nope": 1}}, expect=400)


def test_free_links(owner, member):
    """自由链接：任何表的任何一条都能互相链接，两边都查得到，改类型也不丢。"""
    games = owner.database("游戏", [{"id": "any", "name": "相关", "type": "page_ref"}, {"id": "memo", "name": "备注", "type": "text"}])
    roles = owner.database("角色", [])
    g, r1, r2 = row(owner, games, "原神"), row(owner, roles, "钟离"), row(owner, roles, "胡桃")
    back = lambda pid: {x["page"]["title"]: x["via"] for x in owner.get(f"/pages/{pid}/backlinks")}  # noqa: E731
    owner.tx({"op": "page.props", "id": g, "set": {"any": [r1], "memo": f"最近常用 [[{r2}]]，搭配 [[{r1}]]"}})
    assert back(r1) == {"原神": ["相关", "备注"]} and back(r2) == {"原神": ["备注"]}
    assert owner.get(f"/pages/{r1}")["backlinks"] == 1
    assert owner.get(f"/databases/{roles}/backlinks") == {r1: [g], r2: [g]}
    # 导出时换成标题，搜索摘要里不出现记号
    assert "最近常用 胡桃，搭配 钟离" in owner.http.get(f"/api/pages/{games}/export?format=csv").text
    # 链接列 → 文本列 → 链接列，来回不丢；文字里写着的标题也能认出来
    owner.tx({"op": "prop.convert", "database_id": games, "id": "any", "type": "text"})
    assert rows(owner, games)[g]["props"]["any"] == f"[[{r1}]]"
    owner.tx({"op": "page.props", "id": g, "set": {"any": f"[[{r1}]]，胡桃，没有这个"}})
    owner.tx({"op": "prop.convert", "database_id": games, "id": "any", "type": "page_ref"})
    assert rows(owner, games)[g]["props"]["any"] == [r1, r2]
    # 复制整张表时，指向表内的链接跟着换成副本
    g2 = row(owner, games, "续作", memo=f"前作 [[{g}]]")
    nid = new_id()
    owner.tx({"op": "page.duplicate", "id": games, "new_id": nid})
    copy = {x["title"]: x for x in rows(owner, nid).values()}
    assert copy["续作"]["props"]["memo"] == f"前作 [[{copy['原神']['id']}]]" and copy["原神"]["id"] != g
    owner.tx({"op": "page.props", "id": g, "set": {"any": None, "memo": None}})
    assert "原神" in back(r1) and len(owner.get(f"/pages/{r1}/backlinks")) == 1  # 只剩副本里那条
    # 「反向链接」列：导出时写来源标题；引用它的列删掉、恢复都跟着变，并实时通知
    owner.tx({"op": "prop.create", "database_id": roles, "id": "bk", "name": "被谁提到", "type": "backlinks"})
    owner.tx({"op": "page.props", "id": r1, "set": {"bk": ["x"]}}, expect=400)
    z = zipfile.ZipFile(io.BytesIO(owner.http.get(f"/api/pages/{roles}/export?format=csv").content))
    assert "钟离,原神" in z.read(z.namelist()[0]).decode()
    linked = lambda: owner.get(f"/databases/{roles}/backlinks")  # noqa: E731
    gone = [{"op": "prop.delete", "database_id": nid, "id": i} for i in ("any", "memo")]
    with owner.http.websocket_connect(f"/api/ws?workspace={owner.ws}&client=bk") as w:
        owner.tx(*gone)
        assert set(_recv(w, typ="links")["targets"]) >= {r1, r2}
    assert linked() == {} and back(r1) == {} and g2
    owner.tx({"op": "prop.create", "database_id": nid, "id": "any", "name": "相关", "type": "page_ref"})  # 重做「新建属性」等于恢复
    assert set(linked()) == {r1, r2}
    owner.tx(gone[0])
    # 看不到的人既查不到来源，也不能靠改类型套出标题
    mine = member.database("我的", [{"id": "x", "name": "x", "type": "page_ref"}])
    m = row(member, mine, "m", x=[r1])
    member.tx({"op": "prop.convert", "database_id": mine, "id": "x", "type": "multi_select"})
    assert "x" not in rows(member, mine)[m].get("props", {})


def test_duplicate_deep(owner):
    root = owner.page("根")
    d = owner.database("内嵌", [{"id": "rel", "name": "自引用", "type": "relation", "config": {}}], parent_id=root)
    owner.tx({"op": "prop.update", "database_id": d, "id": "rel", "set": {"config": {"database_id": d}}})
    r1, r2 = row(owner, d, "r1"), row(owner, d, "r2")
    owner.tx({"op": "page.props", "id": r1, "set": {"rel": [r2]}})
    c = owner.page("子", parent_id=root, content={"type": "doc", "content": [{"type": "database", "attrs": {"databaseId": d}}, {"type": "pageLink", "attrs": {"pageId": root}}]})
    nid = new_id()
    owner.tx({"op": "page.duplicate", "id": root, "new_id": nid, "title": "根 (1)"})
    kids = [p for p in owner.boot()["pages"] if p.get("parent_id") == nid]
    nd = next(p for p in kids if p["kind"] == "database")
    nr = {x["title"]: x for x in rows(owner, nd["id"]).values()}
    assert nr["r1"]["props"]["rel"] == [nr["r2"]["id"]] and nr["r2"]["id"] != r2
    nc = next(p for p in kids if p["title"] == "子")
    js = ydoc.to_json(owner.get(f"/docs/{nc['id']}").content)
    assert js["content"][0]["attrs"]["databaseId"] == nd["id"] and js["content"][1]["attrs"]["pageId"] == nid
    assert c != nc["id"]


def test_template(owner):
    d = owner.database("模板库", [{"id": "n", "name": "n", "type": "number"}])
    t = new_id()
    owner.tx({"op": "page.create", "id": t, "db_id": d, "title": "日报", "is_template": True, "props": {"n": 7}, "markdown": "# 今日\n- [ ] 待办"})
    r = new_id()
    owner.tx({"op": "page.create", "id": r, "db_id": d, "template_id": t})
    got = rows(owner, d)[r]
    assert got["props"]["n"] == 7 and not got.get("is_template")
    assert ydoc.to_json(owner.get(f"/docs/{r}").content)["content"][1]["type"] == "taskList"


def test_all_tables_on_one_calendar(owner, member):
    a = owner.database("排期", [{"id": "w", "name": "日期", "type": "date"}, {"id": "due", "name": "截止", "type": "date"}, {"id": "s", "name": "状态", "type": "status", "config": {"options": [{"id": "x", "name": "好", "group": "done"}]}}, {"id": "n", "name": "数", "type": "number"}])
    owner.req("PUT", f"/pages/{a}/share", json={"principal": f"user:{member.id}", "role": "content"})
    b, plain = owner.database("私事", [{"id": "d", "name": "哪天", "type": "date"}]), owner.database("没日期的")
    one, two = row(owner, a, "开会", w={"start": "2026-05-10"}, n=3), row(owner, a, "出差", w={"start": "2026-04-20", "end": "2026-05-02"})
    three, late = row(owner, a, "交稿", due={"start": "2026-05-31T14:30:00.000Z"}), row(owner, b, "看牙", d={"start": "2026-05-12"})
    row(owner, a, "六月的", w={"start": "2026-06-20"})
    gone = row(owner, a, "扔掉的", w={"start": "2026-05-10"})
    owner.tx({"op": "page.trash", "id": gone})
    url = f"/workspaces/{owner.ws}/calendar?start=2026-05-01&end=2026-05-31"
    got = owner.get(url)
    assert {r["id"] for r in got["rows"]} == {one, two, three, late} and got["full"] is False
    assert {t["title"]: [p["id"] for p in t["props"]] for t in got["tables"]}["排期"] == ["w", "due", "s"] and plain not in {t["id"] for t in got["tables"]}
    assert {r["id"] for r in member.get(url)["rows"]} == {one, two, three}  # 别人私人区的表看不到
    owner.tx({"op": "prop.update", "database_id": a, "id": "w", "set": {"config": {"restrict": "hidden"}}})
    seen = member.get(url)
    assert {r["id"] for r in seen["rows"]} == {three} and "w" not in json.dumps([t["props"] for t in seen["tables"]])
    for q in ("start=2026-05-01&end=2027-05-01", "start=x&end=y", "start=2026-05-02&end=2026-05-01"):
        owner.req("GET", f"/workspaces/{owner.ws}/calendar?{q}", 400)


ICS = """BEGIN:VCALENDAR
X-WR-CALNAME:公司\\, 日程
BEGIN:VTIMEZONE
TZID:Asia/Tokyo
BEGIN:STANDARD
DTSTART:19700101T000000
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:weekly
DTSTART;TZID=Asia/Tokyo:20260504T093000
DTEND;TZID=Asia/Tokyo:20260504T100000
RRULE:FREQ=WEEKLY;UNTIL=20260525T003000Z
EXDATE;TZID=Asia/Tokyo:20260511T093000
SUMMARY:周会
 \\; 全员
LOCATION:三楼
BEGIN:VALARM
DESCRIPTION:不该出现
TRIGGER:-PT5M
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:weekly
RECURRENCE-ID;TZID=Asia/Tokyo:20260518T093000
DTSTART;TZID=Asia/Tokyo:20260519T150000
DURATION:PT1H
SUMMARY:周会（改期）
END:VEVENT
BEGIN:VEVENT
UID:holiday
DTSTART;VALUE=DATE:20200503
DTEND;VALUE=DATE:20200506
RRULE:FREQ=YEARLY
SUMMARY:连休
END:VEVENT
BEGIN:VEVENT
UID:bad
DTSTART:乱写
SUMMARY:坏的
END:VEVENT
BEGIN:VEVENT
UID:evil
DTSTART:19010101T000000Z
RRULE:FREQ=SECONDLY
SUMMARY:每秒
END:VEVENT
BEGIN:VEVENT
UID:off
DTSTART:20260506T000000Z
STATUS:CANCELLED
SUMMARY:取消的
END:VEVENT
END:VCALENDAR
"""


def test_outside_calendars(owner, member, monkeypatch):
    from app import net
    calls, body = [], [ICS]

    def fake(method, url, **kw):
        calls.append(url)
        return url, {}, body[0].replace("\n", "\r\n").encode(), 200
    monkeypatch.setattr(net, "fetch", fake)
    s = owner.req("POST", "/calendar-sources", json={"url": "webcal://cal.example.com/a.ics", "color": "blue"})
    assert calls == ["https://cal.example.com/a.ics"] and s["name"] == "公司, 日程"
    owner.req("POST", "/calendar-sources", 400, json={"url": "https://cal.example.com/a.ics"})
    owner.req("POST", "/calendar-sources", 422, json={"url": "https://x.example.com", "color": "url(x)"})
    ev = owner.get(f"/calendar-sources/{s['id']}/events?start=2026-05-01&end=2026-05-31&tz=Asia/Tokyo")
    assert not ev["full"]
    ev = ev["events"]
    assert [(e["title"], e["start"], e.get("end")) for e in ev] == [
        ("连休", "2026-05-03", "2026-05-05"), ("周会; 全员", "2026-05-04T00:30:00Z", "2026-05-04T01:00:00Z"),
        ("周会（改期）", "2026-05-19T06:00:00Z", "2026-05-19T07:00:00Z"), ("周会; 全员", "2026-05-25T00:30:00Z", "2026-05-25T01:00:00Z")]
    assert ev[1]["place"] == "三楼" and "note" not in ev[1] and len(calls) == 1  # 半小时内不重复去取
    member.req("GET", f"/calendar-sources/{s['id']}/events?start=2026-05-01&end=2026-05-31", 404)
    member.req("DELETE", f"/calendar-sources/{s['id']}", 404)
    assert member.get("/calendar-sources") == [] and owner.req("PATCH", f"/calendar-sources/{s['id']}", json={"name": "公司"})["name"] == "公司"
    body[0] = "<html>登录</html>"
    owner.req("POST", "/calendar-sources", 400, json={"url": "https://b.example.com/x"})
    owner.req("DELETE", f"/calendar-sources/{s['id']}")
    assert owner.get("/calendar-sources") == []


def test_ics_hard_cases():
    """怪规则拖不垮，也不连累别的日程；时区、例外按规范来。"""
    import time as clock
    from datetime import date
    from zoneinfo import ZoneInfo

    from app import ics
    tokyo = ZoneInfo("Asia/Tokyo")

    def run(*events, lo=date(2026, 5, 1), hi=date(2026, 5, 31), head=""):
        raw = "BEGIN:VCALENDAR\n" + head + "".join(f"BEGIN:VEVENT\nUID:{i}\n{e}\nEND:VEVENT\n" for i, e in enumerate(events)) + "END:VCALENDAR"
        _, l, zones = ics.parse(raw.replace("\n", "\r\n"))
        return ics.expand(l, zones, lo, hi, tokyo)
    starts = lambda *a, **k: [e["start"] for e in run(*a, **k)[0]]  # noqa: E731
    t = clock.perf_counter()
    good = "DTSTART;VALUE=DATE:20260506"
    for r in ("FREQ=DAILY;INTERVAL=0;BYMONTH=2", "FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", "FREQ=YEARLY;BYDAY=60MO", "FREQ=DAILY;BYEASTER=400", "FREQ=YEARLY;INTERVAL=-1", "FREQ=DAILY;COUNT=99999999999", "FREQ=WEEKLY;BYDAY=", "RRULE", "FREQ=YEARLY;BYMONTHDAY=99"):
        assert "2026-05-06" in starts(f"DTSTART:20260105T000000Z\nRRULE:{r}", good), r
    out, full = run(*["DTSTART:19000101T000000Z\nRRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30;COUNT=5"] * 500)
    assert out == [] and full and clock.perf_counter() - t < 20
    # 很多年前开始的重复日程，再多也不会漏
    for rule, n in (("FREQ=WEEKLY", 1), ("FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR", 5), ("FREQ=DAILY", 7)):
        out, full = run(*[f"DTSTART:20120102T000000Z\nRRULE:{rule}"] * 300, lo=date(2026, 5, 4), hi=date(2026, 5, 10))
        assert len(out) == 300 * n and not full
    # Outlook 的时区名、文件自带的时区
    assert starts("DTSTART;TZID=Central Europe Standard Time:20260505T100000", "DTSTART;TZID=E. Australia Standard Time:20260506T100000") == ["2026-05-05T08:00:00Z", "2026-05-06T00:00:00Z"]
    head = """BEGIN:VTIMEZONE
TZID:自定义
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
"""
    weekly = "DTSTART;TZID=自定义:20260301T100000\nDTEND;TZID=自定义:20260301T110000\nRRULE:FREQ=WEEKLY;UNTIL=20260405T080000Z"
    assert starts(weekly, lo=date(2026, 3, 15), hi=date(2026, 4, 20), head=head) == ["2026-03-15T09:00:00Z", "2026-03-22T09:00:00Z", "2026-03-29T08:00:00Z", "2026-04-05T08:00:00Z"]
    # 加出来的日期按它自己的时区；例外只写日期也算数
    assert starts("DTSTART;TZID=Asia/Tokyo:20260505T100000\nRDATE:20260510T010000Z") == ["2026-05-05T01:00:00Z", "2026-05-10T01:00:00Z"]
    assert starts("DTSTART;TZID=Asia/Tokyo:20260505T100000\nRRULE:FREQ=DAILY;COUNT=3\nEXDATE;VALUE=DATE:20260506") == ["2026-05-05T01:00:00Z", "2026-05-07T01:00:00Z"]
    # 每月 31 号、二月 29 日、每月最后一个工作日
    assert starts("DTSTART;VALUE=DATE:20250131\nRRULE:FREQ=MONTHLY", lo=date(2026, 4, 1), hi=date(2026, 6, 30)) == ["2026-05-31"]
    assert starts("DTSTART;VALUE=DATE:20240229\nRRULE:FREQ=YEARLY", lo=date(2028, 2, 1), hi=date(2028, 3, 31)) == ["2028-02-29"]
    assert starts("DTSTART;VALUE=DATE:20240131\nRRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1") == ["2026-05-29"]
    # 混写「第几个星期几」和「每个星期几」：取并集
    assert starts("DTSTART;VALUE=DATE:20260101\nRRULE:FREQ=MONTHLY;BYDAY=1MO,SU", hi=date(2026, 5, 10)) == ["2026-05-03", "2026-05-04", "2026-05-10"]


def test_calendar_feed(owner, member, outsider, monkeypatch):
    ts = owner.boot()["teamspaces"][0]["id"]
    d = owner.database("排期, 春季", [{"id": "when", "name": "日期", "type": "date"}, {"id": "n", "name": "数", "type": "number"}], teamspace_id=ts)
    day = lambda n: (datetime.now(timezone.utc) + timedelta(days=n)).strftime("%Y-%m-%d")
    long = "很长的标题" * 20
    whole = row(owner, d, "开会; 讨论\\", when={"start": day(1), "end": day(2)})
    row(owner, d, long, when={"start": "2099-01-02T03:04:00.000Z", "end": "2099-01-02T04:00:00.000Z"})
    row(owner, d, "太久以前", when={"start": day(-800)})
    row(owner, d, "没有日期")
    secret, gone = row(owner, d, "只有我能看", when={"start": day(3)}), row(owner, d, "扔掉的", when={"start": day(3)})
    owner.tx({"op": "page.trash", "id": gone})
    path = f"/databases/{d}/calendar/when"
    assert owner.get(path)["token"] is None
    owner.req("POST", f"/databases/{d}/calendar/n", 400)
    outsider.req("POST", path, 404)
    token = owner.req("POST", path)["token"]
    assert owner.req("POST", path)["token"] == token == owner.get(path)["token"]
    theirs = member.req("POST", path)["token"]
    assert theirs != token

    anon = TestClient(app)
    def feed(k, expect=200):
        r = anon.get(f"/api/calendar/{k}.ics")
        assert r.status_code == expect
        return r
    r = feed(token)
    assert r.headers["content-type"].startswith("text/calendar") and all(len(x) <= 75 for x in r.content.split(b"\r\n"))
    text = r.text.replace("\r\n ", "")
    assert "X-WR-CALNAME:排期\\, 春季" in text and "SUMMARY:开会\\; 讨论\\\\" in text and f"SUMMARY:{long}" in text and f"/p/{whole}\r\n" in text
    assert f"DTSTART;VALUE=DATE:{day(1).replace('-', '')}" in text and f"DTEND;VALUE=DATE:{day(3).replace('-', '')}" in text  # 全天的结束日不含在内，要多一天
    assert "DTSTART:20990102T030400Z\r\nDTEND:20990102T040000Z" in text
    assert text.count("BEGIN:VEVENT") == 3 and "太久以前" not in text and "扔掉的" not in text
    assert owner.get(path)["last_used_at"]

    monkeypatch.setattr(feeds, "MAX_EVENTS", 1)
    assert "20990102" in feed(token).text  # 装不下时留将来的
    monkeypatch.undo()

    # 按订阅人的权限给：别人看不到的条目不出现；库里看不到了，网址随即失效
    owner.req("PUT", f"/pages/{secret}/inherit", json={"inherit": False})
    assert "只有我能看" in feed(token).text and "只有我能看" not in feed(theirs).text
    owner.req("DELETE", path)
    feed(token, 404)
    feed(theirs)
    owner.tx({"op": "page.trash", "id": d})
    feed(theirs, 404)
    assert member.req("DELETE", path)


def test_audit(owner, member, outsider):
    me, ts, path = member.id, owner.boot()["teamspaces"][0]["id"], f"/workspaces/{owner.ws}/audit"
    member.get(path, 403)
    outsider.get(path, 404)
    shared, private = owner.page("公开计划", teamspace_id=ts), member.page("我的日记")
    first = owner.get(path)["items"][0]["id"] if owner.get(path)["items"] else ""
    owner.req("PUT", f"/pages/{shared}/share", json={"principal": f"user:{me}", "role": "edit"})
    owner.req("PUT", f"/pages/{shared}/share", json={"principal": f"user:{me}", "role": "edit"})  # 没有变化，不记
    owner.req("PUT", f"/pages/{shared}/publish", json={"enabled": True})
    member.req("PUT", f"/pages/{private}/share", json={"principal": "public", "role": "view"})
    member.req("PUT", f"/pages/{private}/share", json={"principal": "public", "role": None})
    member.get(f"/pages/{private}/export")
    owner.req("PATCH", f"/workspaces/{owner.ws}/members/{me}", json={"role": "admin"})
    owner.req("PATCH", f"/workspaces/{owner.ws}/members/{me}", json={"role": "member"})
    for u, p in ((owner, shared), (member, private)):
        u.tx({"op": "page.trash", "id": p}, {"op": "page.purge", "id": p})
    l = [x for x in owner.get(path)["items"] if x["id"] > first]
    assert [x["action"] for x in reversed(l)] == ["page.share", "page.publish", "page.share", "page.share", "page.export", "member.role", "member.role", "page.purge", "page.purge"]
    assert l[-1]["by"]["id"] == owner.id and l[-1]["data"]["user"]["id"] == me and l[-1]["data"]["role"] == "edit"
    assert "我的日记" not in json.dumps(l, ensure_ascii=False)  # 管理员看得到发生了什么，看不到别人私人页面的标题
    assert l[0]["data"] == {"count": 1} and l[1]["data"]["title"] == "公开计划"
    assert {x["action"] for x in owner.get(path + "?kind=member")["items"]} <= {"member.role", "member.invite", "member.join", "member.remove", "member.uninvite"}
    assert all(x["id"] < l[0]["id"] for x in owner.get(f"{path}?before={l[0]['id']}")["items"])

    # 服务器一级：改规则要记，密钥只记改过、不记内容
    owner.req("PATCH", "/admin/settings", json={"ai_key": "sk-secret", "trash_days": 31})
    owner.req("PATCH", "/admin/settings", json={"ai_key": "", "trash_days": 30})
    s = owner.get("/admin/audit")["items"]
    assert {x["data"]["key"] for x in s[:4]} == {"ai_key", "trash_days"} and "sk-secret" not in json.dumps(s)
    member.get("/admin/audit", 403)
    # 到期清理
    with write_session() as db:
        db.execute(update(AuditEntry).where(AuditEntry.id == l[0]["id"]).values(created_at=1))
    jobs.expire()
    assert l[0]["id"] not in [x["id"] for x in owner.get(path)["items"]]


def test_automation(owner, member):
    d = owner.database("流程", [{"id": "st", "name": "状态", "type": "status", "config": {"options": [{"id": "todo", "name": "待办"}, {"id": "done", "name": "完成"}]}}, {"id": "at", "name": "完成时间", "type": "date"}],
                       teamspace_id=owner.boot()["teamspaces"][0]["id"])
    a = owner.req("POST", f"/databases/{d}/automations", json={"name": "完成", "trigger": {"type": "prop_changed", "prop_id": "st", "to": "done"},
                                                              "actions": [{"type": "set_props", "set": {"at": "$today"}}, {"type": "notify", "user_ids": [member.id], "message": "{{title}} 完成了"}]})
    r = row(owner, d, "任务A", st="todo")
    assert "at" not in rows(owner, d)[r]["props"]
    owner.tx({"op": "page.props", "id": r, "set": {"st": "done"}})
    assert rows(owner, d)[r]["props"]["at"]["start"]
    assert any(n["type"] == "automation" and n["data"]["message"] == "任务A 完成了" for n in member.get(f"/workspaces/{owner.ws}/inbox")["items"])
    owner.req("DELETE", f"/automations/{a['id']}")
    assert automations.due({"type": "schedule", "every": "day", "at": "00:00"}, 0, 0)
    assert not automations.due({"type": "schedule", "every": "day", "at": "00:00"}, int(time.time() * 1000), 0)


def test_automation_actions(owner, member):
    """多触发条件、附加条件、变量、加减、批量改条目、归档，以及入站 Webhook。"""
    st = {"options": [{"id": "todo", "name": "待办"}, {"id": "done", "name": "完成"}]}
    proj = owner.database("项目", [{"id": "n", "name": "完成数", "type": "number"}, {"id": "log", "name": "记录", "type": "text"}])
    d = owner.database("任务", [{"id": "st", "name": "状态", "type": "status", "config": st}, {"id": "p", "name": "项目", "type": "page_ref"}, {"id": "own", "name": "负责人", "type": "person"},
                             {"id": "due", "name": "截止", "type": "date"}, {"id": "tag", "name": "标签", "type": "multi_select", "config": {"options": []}}])
    owner.tx({"op": "prop.create", "database_id": proj, "id": "tasks", "name": "任务", "type": "page_ref"})
    a = row(owner, proj, "官网")
    make = lambda **kw: owner.req("POST", f"/databases/{d}/automations", json={"name": "x", "actions": [], **kw})  # noqa: E731
    owner.req("POST", f"/databases/{d}/automations", 400, json={"name": "x", "trigger": {"type": "row_added", "or": [{"type": "schedule"}]}, "actions": []})
    make(trigger={"type": "prop_changed", "prop_id": "st", "to": "done", "or": [{"type": "row_added"}], "where": [{"prop": "st", "op": "is", "value": "done"}, {"prop": "p", "op": "filled"}]},
         actions=[{"type": "edit_rows", "database_id": proj, "where": [{"prop": "tasks", "op": "this"}], "set": {"n": {"$add": 1}, "log": "{{title}}（{{负责人}}）→ {{状态}}"}}, {"type": "archive"}])
    t1, t2 = row(owner, d, "写首页", st="todo", p=[a], own=[owner.id]), row(owner, d, "别的", st="todo")
    owner.tx({"op": "page.props", "id": a, "set": {"tasks": [t1]}})
    other = row(owner, proj, "没有链接的项目")
    assert "n" not in rows(owner, proj)[a]["props"]  # 新建时状态不是完成
    owner.tx({"op": "page.props", "id": t2, "set": {"st": "done"}})
    assert "archived_at" not in rows(owner, d)[t2]  # 没填项目，条件不满足
    owner.tx({"op": "page.props", "id": t1, "set": {"st": "done", "due": {"start": "2026-01-01"}}})
    got = rows(owner, proj)
    assert got[a]["props"]["n"] == 1 and got[a]["props"]["log"] == "写首页（owner）→ 完成" and "n" not in got[other].get("props", {})
    assert rows(owner, d)[t1]["archived_at"]
    # 没写条件的批量修改不执行，除非明说是全部
    for all_ in (False, True):
        x = make(trigger={"type": "webhook"}, actions=[{"type": "edit_rows", "database_id": proj, "all": all_, "set": {"n": 9}}])
        url = f"/api/hooks/{x['id']}/{x['trigger']['secret']}"
        assert TestClient(app).post(url).json() == {"ok": True}
        assert {r["props"].get("n") for r in rows(owner, proj).values() if r.get("props")} == ({9} if all_ else {1})
    # 入站 Webhook：按 JSON 建条目，文字自动认成各种类型
    x = make(trigger={"type": "webhook", "secret": "自己写的不算"}, actions=[{"type": "create_row", "title": "{{body.issue.title}}", "props": {
        "st": {"$text": "{{body.state}}"}, "tag": {"$text": "{{body.labels.0}}, 外部"}, "own": {"$text": "{{body.who}}"}, "due": {"$text": "{{body.due}}"}, "p": {"$text": "官网"}}}])
    secret = x["trigger"]["secret"]
    assert len(secret) > 20
    web = TestClient(app)
    assert web.post(f"/api/hooks/{x['id']}/wrong", json={}).status_code == 404 and web.post(f"/api/hooks/{x['id']}/{secret}", content="{坏").status_code == 400
    r = web.post(f"/api/hooks/{x['id']}/{secret}", json={"issue": {"title": "登录报错"}, "state": "待办", "labels": ["bug"], "who": "Owner", "due": "2026-05-01"})
    assert r.json() == {"ok": True}
    new = next(r for r in rows(owner, d).values() if r["title"] == "登录报错")["props"]
    names = {o["id"]: o["name"] for o in next(p for p in owner.get(f"/databases/{d}")["props"] if p["id"] == "tag")["config"]["options"]}
    assert (new["st"], new["own"], new["due"]["start"], new["p"], [names[i] for i in new["tag"]]) == ("todo", [owner.id], "2026-05-01", [a], ["bug", "外部"])
    again = owner.req("PUT", f"/automations/{x['id']}", json={"name": "改名", "trigger": {"type": "webhook"}, "actions": [], "enabled": False})
    assert again["trigger"]["secret"] == secret and web.post(f"/api/hooks/{x['id']}/{secret}").status_code == 404


def test_automation_template(owner):
    """定时新建可以套用模板；模板后来删了，照样建出空白的条目。"""
    d = owner.database("周报", [{"id": "k", "name": "类型", "type": "text"}])
    tpl = new_id()
    owner.tx({"op": "page.create", "id": tpl, "db_id": d, "is_template": True, "title": "模板名", "props": {"k": "例会"}})
    a = owner.req("POST", f"/databases/{d}/automations", json={"name": "每周", "trigger": {"type": "schedule", "every": "day", "at": "00:00"}, "actions": [{"type": "create_row", "title": "本周", "template_id": tpl}]})

    def fire():
        with write_session() as db:
            db.execute(update(Automation).where(Automation.id == a["id"]).values(last_run_at=1))
        jobs.run_scheduled()
        return [r.get("props", {}).get("k") for r in rows(owner, d).values() if r["title"] == "本周"]
    assert fire() == ["例会"]
    owner.tx({"op": "page.trash", "id": tpl})
    assert sorted(fire(), key=str) == [None, "例会"]


def test_scheduled_isolation(owner, monkeypatch):
    """一条定时自动化出错，不影响排在后面的，也不会每一轮都重来。"""
    d = owner.database("定时", [])
    ids = {n: owner.req("POST", f"/databases/{d}/automations", json={"name": n, "trigger": {"type": "schedule", "every": "day", "at": "00:00"},
                                                                     "actions": [{"type": "create_row", "title": "日报"}]})["id"] for n in ("坏", "好")}
    with write_session() as db:
        db.execute(update(Automation).where(Automation.id.in_(ids.values())).values(last_run_at=1))
    real, tried = automations.execute, []

    def execute(tx, a, page):
        tried.append(a.name)
        if a.name == "坏":
            raise RuntimeError("boom")
        real(tx, a, page)
    monkeypatch.setattr(automations, "execute", execute)
    jobs.run_scheduled()
    jobs.run_scheduled()
    assert sorted(tried) == ["坏", "好"] and [r["title"] for r in rows(owner, d).values()] == ["日报"]
    assert {a["id"]: bool(a["last_error"]) for a in owner.get(f"/databases/{d}/automations")} == {ids["坏"]: True, ids["好"]: False}
    # 改时间后不立刻补跑
    owner.req("PUT", f"/automations/{ids['好']}", json={"name": "好", "trigger": {"type": "schedule", "every": "day", "at": "00:01"}, "actions": []})
    jobs.run_scheduled()
    assert len(tried) == 2


def test_schedule_month_end(monkeypatch):
    t = {"type": "schedule", "every": "month", "day": 31, "at": "09:00"}
    at = lambda *d: monkeypatch.setattr(automations, "now", lambda: int(datetime(*d, 10, tzinfo=timezone.utc).timestamp() * 1000))  # noqa: E731
    at(2026, 4, 30)
    assert automations.due(t, 0, 0)
    at(2026, 4, 29)
    assert not automations.due(t, 0, 0)
    at(2026, 5, 30)
    assert not automations.due(t, 0, 0)


def test_form(owner):
    d = owner.database("报名", [{"id": "mail", "name": "邮箱", "type": "email"}])
    v = new_id()
    owner.tx({"op": "view.create", "database_id": d, "id": v, "type": "form", "name": "表单", "config": {"public": True, "questions": [{"id": "title", "required": True}, {"id": "mail"}]}})
    anon = TestClient(app, headers={"X-Gotion": "1"})
    assert [q["id"] for q in anon.get(f"/api/forms/{v}").json()["questions"]] == ["title", "mail"]
    assert anon.post(f"/api/forms/{v}", json={"values": {"mail": "a@b.c"}}).json()["code"] == "field_required"
    assert anon.post(f"/api/forms/{v}", json={"values": {"title": "小明", "mail": "a@b.c"}}).status_code == 200
    assert [r["title"] for r in rows(owner, d).values()] == ["小明"]
    owner.tx({"op": "view.update", "id": v, "set": {"config": {"public": None}}})
    assert anon.get(f"/api/forms/{v}").status_code == 404


def test_form_records_member(owner, member, outsider):
    """登录成员提交时可以记为本人；也可以只让空间成员填。"""
    d, v = owner.database("报销"), new_id()
    owner.tx({"op": "view.create", "database_id": d, "id": v, "type": "form", "name": "表单", "config": {"public": True}})
    anon = TestClient(app, headers={"X-Gotion": "1"})
    send = lambda c, title: c.post(f"/api/forms/{v}", json={"values": {"title": title}}).status_code
    assert send(member.http, "默认") == 200
    owner.tx({"op": "view.update", "id": v, "set": {"config": {"record_user": True}}})
    assert [send(member.http, "成员"), send(outsider.http, "外人"), send(anon, "匿名")] == [200, 200, 200]
    assert {r["title"]: r["created_by"] for r in rows(owner, d).values()} == {"默认": owner.id, "成员": member.id, "外人": owner.id, "匿名": owner.id}
    owner.tx({"op": "view.update", "id": v, "set": {"config": {"members_only": True}}})
    assert [send(member.http, "x"), send(outsider.http, "x"), send(anon, "x")] == [200, 404, 401]
    assert anon.get(f"/api/forms/{v}").json()["code"] == "login_required"


def test_excerpts_respect_access(owner, outsider):
    p = owner.page("有正文")
    with write_session() as db:
        db.merge(PageText(page_id=p, text="开头" + "字" * 1000))
    ask = lambda u: u.http.post("/api/pages/excerpts", json={"ids": [p, new_id()]}).json()
    assert ask(owner)[p].startswith("开头字") and len(ask(owner)[p]) == 600
    assert ask(outsider) == {}


def test_html_preview_is_isolated(owner):
    r = owner.http.get("/api/sandbox")
    assert "sandbox allow-scripts" in r.headers["content-security-policy"] and "allow-same-origin" not in r.headers["content-security-policy"]


def test_original_without_suggestions():
    """未采纳的建议不进入公开页、导出和搜索；JSON 往返后标记与属性不丢。"""
    ins, dele = {"type": "sugIns", "attrs": {"id": "a"}}, {"type": "sugDel", "attrs": {"id": "a"}}
    tag = lambda k: {"sug": {"id": "a", "t": k}}
    p = lambda *t, **a: {"type": "paragraph", "attrs": {"id": "x", **a}, "content": [{"type": "text", "text": s, **({"marks": [m]} if m else {})} for s, m in t]}
    li = lambda *c, **a: {"type": "listItem", "attrs": {"id": "l", **a}, "content": list(c)}
    doc = {"type": "doc", "content": [
        p(("留", None), ("加", ins), ("删", dele)), p(("新", ins), ("尾", None), **tag("ins")), p(("整段新增", ins), **tag("ins")), p(("整段删除", None), **tag("del")),
        {"type": "bulletList", "attrs": {"id": "b"}, "content": [li(p(("甲", None))), li(p(("乙", None)), p(("丙", None)), **tag("ins"))]},
        {"type": "codeBlock", "attrs": {"id": "c", **tag("ins")}, "content": [{"type": "text", "text": "x=1"}]},
    ]}
    out = ydoc.to_json(ydoc.original_state(ydoc.from_json(doc)))["content"]
    text = lambda n: n.get("text", "") + "".join(map(text, n.get("content", ())))
    assert [text(n) for n in out] == ["留删尾", "整段删除", "甲乙丙"] and "sug" not in json.dumps(out)
    assert [[text(x) for x in i["content"]] for i in out[2]["content"]] == [["甲乙", "丙"]]


def test_verified(owner, member):
    p = owner.page("制度")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": "workspace", "role": "content"})
    until = now() + 3600_000
    owner.tx({"op": "page.update", "id": p, "set": {"settings": {"verified": {"by": "forged", "at": 1, "until": until}}}})
    v = owner.get(f"/pages/{p}")["page"]["settings"]["verified"]
    assert v["by"] == owner.id and v["at"] > 1 and v["until"] == until
    member.tx({"op": "page.update", "id": p, "set": {"settings": {"verified": None}}}, expect=403)
    # 到期提醒验证人复核；副本不带验证标记
    with write_session() as db:
        db.query(Reminder).filter_by(page_id=p).one().remind_at = now() - 1
    jobs.send_reminders()
    assert any(n["type"] == "verify" and n["page_id"] == p for n in owner.get(f"/workspaces/{owner.ws}/inbox")["items"])
    c = new_id()
    owner.tx({"op": "page.duplicate", "id": p, "new_id": c})
    assert "verified" not in (owner.get(f"/pages/{c}")["page"].get("settings") or {})


def test_viewers(owner, member):
    p = owner.page("公告")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": "workspace", "role": "view"})
    member.req("PUT", f"/pages/{p}/visit"), member.req("PUT", f"/pages/{p}/visit")
    assert {x["user_id"]: x["count"] for x in owner.get(f"/pages/{p}/viewers")} == {member.id: 2}
    member.get(f"/pages/{p}/viewers", 403)
    member.req("PATCH", "/me", json={"settings": {"hide_visits": True}})
    assert owner.get(f"/pages/{p}/viewers") == []
    member.req("PATCH", "/me", json={"settings": {"hide_visits": None}})


def test_form_conditions(owner):
    opts = [{"id": "y", "name": "参加"}, {"id": "n", "name": "不参加"}]
    d = owner.database("聚会", [{"id": "go", "name": "来吗", "type": "select", "config": {"options": opts}}, {"id": "food", "name": "忌口", "type": "text"}, {"id": "why", "name": "详情", "type": "text"}])
    v = new_id()
    owner.tx({"op": "view.create", "database_id": d, "id": v, "type": "form", "name": "表单", "config": {"public": True, "questions": [
        {"id": "title"}, {"id": "go", "required": True}, {"id": "food", "required": True, "when": {"id": "go", "any": ["y"]}}, {"id": "why", "required": True, "when": {"id": "food"}}]}})
    anon = TestClient(app, headers={"X-Gotion": "1"})
    send = lambda **v2: anon.post(f"/api/forms/{v}", json={"values": v2})
    assert send(title="甲", go="y").json()["detail"] == "food"
    assert send(title="甲", go="y", food="花生").json()["detail"] == "why"
    # 不参加：后面两题都不出现，不校验必填，硬塞的值也不写入
    assert send(title="乙", go="n", food="花生", why="x").status_code == 200
    assert [r["props"] for r in rows(owner, d).values()] == [{"go": "n"}]


def test_import_csv(owner):
    d = owner.database("导入")
    text = "名称,价格,日期,链接\n苹果,\"1,200\",2026/3/5,https://a.b\n梨,3,2026-03-06,https://c.d\n"
    res = owner.req("POST", f"/databases/{d}/import", files={"file": ("x.csv", text.encode("gb18030"))}, data={"has_header": "true"})
    assert res == {"rows": 2, "columns": 3}
    assert [(x["type"], x["data"]) for x in owner.get(f"/databases/{d}/activity")["items"]][0] == ("imported", {"count": 2})  # 整批只记一条
    b = owner.get(f"/databases/{d}")
    types = {p["name"]: (p["type"], p["id"]) for p in b["props"]}
    assert types["价格"][0] == "number" and types["日期"][0] == "date" and types["链接"][0] == "url"
    apple = next(r for r in b["rows"] if r["title"] == "苹果")
    assert apple["props"][types["价格"][1]] == 1200 and apple["props"][types["日期"][1]] == {"start": "2026-03-05"}


def test_markdown_embeds_database(owner):
    d = owner.database("清单")
    p = owner.page("总览", markdown=f"前言\n\n![[{d}]]\n\n行内的 ![[{d}]] 不算")
    with read_session() as db:
        assert [n["type"] for n in ydoc.to_json(ydoc.load_state(db, p))["content"]] == ["paragraph", "database", "paragraph"]


def test_duplicate_dashboard(owner):
    d, other = owner.database("主表"), owner.database("别的表")
    v, w1, w2 = new_id(), new_id(), new_id()
    owner.tx({"op": "view.create", "id": v, "database_id": d, "name": "总览", "type": "dashboard", "config": {"widgets": [{"id": w1, "db": d, "w": 6, "h": 300}, {"id": w2, "db": other, "w": 6, "h": 300}], "globals": [{"id": "g", "db": d, "prop": "title", "op": "contains", "value": "x"}]}},
             {"op": "view.create", "id": new_id(), "database_id": d, "host_id": w1, "name": "甲", "type": "table"}, {"op": "view.create", "id": new_id(), "database_id": other, "host_id": w2, "name": "乙", "type": "table"})
    n = new_id()
    owner.tx({"op": "page.duplicate", "id": d, "new_id": n})
    views = owner.get(f"/databases/{n}")["views"]
    c = next(x for x in views if x["type"] == "dashboard")["config"]
    a, b = c["widgets"]
    assert (a["db"], b["db"], c["globals"][0]["db"]) == (n, other, n) and not {a["id"], b["id"]} & {w1, w2}
    assert [x["name"] for x in views if x["host_id"] == a["id"]] == ["甲"]
    assert [x["name"] for x in owner.get(f"/databases/{other}")["views"] if x["host_id"] == b["id"]] == ["乙"]


def test_place(owner):
    from app.values import clean, parse_place
    assert parse_place("江の島 (35.2997, 139.4801)") == {"name": "江の島", "lat": 35.2997, "lng": 139.4801}
    assert parse_place("https://www.google.com/maps/place/Kamakura+Station/@35.3191,139.5506,17z") == {"name": "Kamakura Station", "lat": 35.3191, "lng": 139.5506}
    assert parse_place("https://www.openstreetmap.org/#map=15/35.3191/139.5506") == {"lat": 35.3191, "lng": 139.5506}
    assert parse_place("3, 4 号会议室") == {"name": "3, 4 号会议室"} and parse_place("95.5, 10.5") == {"name": "95.5, 10.5"}
    assert clean("place", {"name": "甲", "lat": 99, "lng": 0, "x": 1}, {}) == {"name": "甲"}
    # 文字 → 地点 → CSV → 再导入，坐标不丢
    d = owner.database("去过", [{"id": "at", "name": "地点", "type": "text"}])
    a, b = row(owner, d, "车站", at="镰仓站 (35.3191, 139.5506)"), row(owner, d, "海边", at="由比滨")
    owner.tx({"op": "prop.convert", "database_id": d, "id": "at", "type": "place"})
    assert rows(owner, d)[a]["props"]["at"] == {"name": "镰仓站", "lat": 35.3191, "lng": 139.5506} and rows(owner, d)[b]["props"]["at"] == {"name": "由比滨"}
    z = zipfile.ZipFile(io.BytesIO(owner.http.get(f"/api/pages/{d}/export?format=csv").content))
    csv = z.read(z.namelist()[0])
    owner.req("POST", f"/databases/{d}/import", files={"file": ("x.csv", csv)}, data={"has_header": "true"})
    assert [r["props"]["at"] for r in rows(owner, d).values() if r["title"] == "车站"] == [{"name": "镰仓站", "lat": 35.3191, "lng": 139.5506}] * 2
    assert owner.get(f"/workspaces/{owner.ws}/search?q=由比滨")["results"]


def test_geocoder(owner, member, monkeypatch):
    from app import net
    from app.routers import geo
    calls = []

    def fetch(method, url, **kw):
        calls.append((url, kw["headers"]["Accept-Language"]))
        one = {"lat": "35.3191", "lon": "139.5506", "name": "鎌倉駅", "display_name": "鎌倉駅, 鎌倉市"}
        return url, {}, json.dumps(one if "/reverse" in url else [one]).encode(), 200
    monkeypatch.setattr(net, "fetch", fetch)
    monkeypatch.setattr(geo, "GAP", 0)
    hit = {"name": "鎌倉駅", "address": "鎌倉駅, 鎌倉市", "lat": 35.3191, "lng": 139.5506}
    ja = {"Accept-Language": "ja"}
    assert member.get("/geo?q=鎌倉", headers=ja) == member.get("/geo?q=鎌倉", headers=ja) == [hit] and len(calls) == 1  # 第二次走缓存
    assert "q=%E9%8E%8C%E5%80%89" in calls[0][0] and calls[0][1] == "ja"
    assert member.get("/geo?lat=35.3191&lng=139.5506") == [hit] and member.get("/geo?q=%20") == []
    owner.req("PATCH", "/admin/settings", 400, json={"map_link": "javascript:alert(1)"})
    try:
        v = owner.req("PATCH", "/admin/settings", json={"map_geocoder": "", "map_tiles": " "})["values"]
        assert v["map_geocoder"] == "" and v["map_tiles"].startswith("https://tile.openstreetmap.org")
        assert member.get("/geo?q=鎌倉", 403)["code"] == "geocoder_off" and member.get("/boot")["map"]["search"] is False
    finally:
        owner.req("PATCH", "/admin/settings", json={"map_geocoder": "https://nominatim.openstreetmap.org"})


# ── 实时与正文 ───────────────────────────────────────────
def _frame(kind, doc, data=b""):
    return bytes([kind]) + doc.encode() + data


def _recv(ws, kind=None, typ=None):
    for _ in range(30):
        m = ws.receive()
        if kind and m.get("bytes") and m["bytes"][0] == kind:
            return m["bytes"][33:]
        if typ and m.get("text") and json.loads(m["text"]).get("type") == typ:
            return json.loads(m["text"])
    raise AssertionError("未收到预期消息")


def test_realtime_sync(owner, member):
    p = owner.page("协作", teamspace_id=owner.boot()["teamspaces"][0]["id"])
    url = f"/api/ws?workspace={owner.ws}"
    with owner.http.websocket_connect(url + "&client=c1") as w1, member.http.websocket_connect(url + "&client=c2") as w2:
        for w in (w1, w2):
            w.send_bytes(_frame(1, p, b"\x00"))
            assert _recv(w, 6) == b"write"
            _recv(w, 5)
        update = ydoc.from_json({"content": [{"type": "paragraph", "content": [{"type": "text", "text": "协作内容 "}, {"type": "mention", "attrs": {"kind": "user", "id": owner.id, "label": "owner"}}]}]})
        w2.send_bytes(_frame(2, p, update))
        assert _recv(w2, 7) == b""
        assert _recv(w1, 2) == update
        assert _recv(w1, typ="notification")["notification"]["type"] == "mention"
        # 权限变更即时生效
        owner.req("PUT", f"/pages/{p}/inherit", json={"inherit": False})
        assert _recv(w2, 6) == b"none"
        w2.send_bytes(_frame(2, p, update))
        assert _recv(w2, 6) == b"none"
    assert owner.get(f"/workspaces/{owner.ws}/search?q=协作内容")["results"][0]["id"] == p
    vs = owner.get(f"/pages/{p}/versions")
    assert vs and vs[0]["created_by"] == member.id


def test_bind_synced_doc(owner, member):
    """同步块的内容独立成文档：首次打开时登记归属，之后不能被改挂到别的页面。"""
    p, mine, doc = owner.page("同步块所在页"), member.page("别人的页"), new_id()
    upd = ydoc.from_json({"content": [{"type": "paragraph", "content": [{"type": "text", "text": "共享内容"}]}]})
    with owner.http.websocket_connect(f"/api/ws?workspace={owner.ws}&client=b1") as w:
        w.send_bytes(_frame(8, doc, p.encode()))
        w.send_bytes(_frame(1, doc, b"\x00"))
        assert _recv(w, 6) == b"write"
        _recv(w, 5)
        w.send_bytes(_frame(2, doc, upd))
        assert _recv(w, 7) == b""
    with member.http.websocket_connect(f"/api/ws?workspace={owner.ws}&client=b2") as w:
        w.send_bytes(_frame(8, doc, mine.encode()))
        w.send_bytes(_frame(1, doc, b"\x00"))
        assert _recv(w, 6) == b"none"


def test_record_revision_and_big_events(owner, member):
    """版本号只增不减；一次改几十页时通知超过 NOTIFY 的 8KB，也要完整送到。"""
    ts = owner.boot()["teamspaces"][0]["id"]
    ids = [owner.page("短", teamspace_id=ts) for _ in range(30)]
    rev = owner.get(f"/pages/{ids[0]}")["page"]["rev"]
    with member.http.websocket_connect(f"/api/ws?workspace={owner.ws}&client=big") as w:
        out = owner.tx(*({"op": "page.update", "id": i, "set": {"title": "很长的标题" * 60}} for i in ids))
        now = {p["id"]: p["rev"] for p in out["pages"]}
        assert all(r > rev for r in now.values())
        got = _recv(w, typ="records")["pages"]
        assert {p["id"] for p in got} == set(ids) and all(p["rev"] == now[p["id"]] and len(p["title"]) == 300 for p in got)


def test_rebuild_search_index(owner):
    """索引格式升级后在后台整体重建。"""
    from sqlalchemy import text

    from app import config, jobs
    from app.db import write_session
    from app.models import Setting
    if config.IS_SQLITE:
        pytest.skip("只有 PostgreSQL 需要")
    p = owner.page("重建索引 o'neil", content={"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "犀牛出没"}]}]})
    find = lambda q: [r["id"] for r in owner.get(f"/workspaces/{owner.ws}/search?q={q}")["results"]]  # noqa: E731
    assert find("犀牛") == find("o'neil") == [p]
    with write_session() as db:
        db.execute(text("TRUNCATE page_fts"))
        db.merge(Setting(key="_index", value=1))
    assert find("犀牛") == []
    jobs.rebuild_index()
    assert find("犀牛") == find("犀") == [p]


def test_ws_rejects_strangers(owner, outsider):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as e, outsider.http.websocket_connect(f"/api/ws?workspace={owner.ws}") as w:
        w.receive_text()
    assert e.value.code == 4401
    with pytest.raises(WebSocketDisconnect), owner.http.websocket_connect(f"/api/ws?workspace={owner.ws}", headers={"origin": "https://evil.example"}) as w:
        w.receive_text()


def test_history_restore(owner):
    p = owner.page("历史", markdown="第一版")
    tok = owner.req("POST", f"/workspaces/{owner.ws}/tokens", json={"name": "t"})["token"]
    api = TestClient(app, headers={"Authorization": f"Bearer {tok}"})
    v1 = owner.get(f"/pages/{p}/versions")[0]["id"]
    with write_session() as db:  # 让第一版超出合并窗口
        from app.models import PageVersion
        db.get(PageVersion, v1).created_at -= 3_600_000
    assert api.post(f"/api/v1/pages/{p}/content", json={"markdown": "第二版", "mode": "replace"}).status_code == 200
    assert "第二版" in api.get(f"/api/v1/pages/{p}").json()["markdown"]
    owner.req("POST", f"/pages/{p}/versions/{v1}/restore")
    assert owner.get(f"/pages/{p}/markdown")["markdown"].strip().endswith("第一版")
    assert len(owner.get(f"/pages/{p}/versions")) == 3


def test_compaction(owner):
    p = owner.page("压缩")
    with write_session() as db:
        ydoc.ensure_doc(db, p, p)
        d = pycrdt.Doc()
        frag = d.get("default", type=pycrdt.XmlFragment)
        for i in range(100):
            sv = d.get_state()
            el = frag.children.append(pycrdt.XmlElement("paragraph"))
            el.children.append(pycrdt.XmlText(f"行{i}"))
            ydoc.append_update(db, p, d.get_update(sv), owner.id)
    before = ydoc.to_json(owner.get(f"/docs/{p}").content)
    with write_session() as db:
        from app import derive
        derive.derive(db, p, owner.id)
    with read_session() as db:
        from sqlalchemy import func, select
        from app.models import DocUpdate
        assert db.scalar(select(func.count()).select_from(DocUpdate).where(DocUpdate.doc_id == p)) == 0
    assert ydoc.to_json(owner.get(f"/docs/{p}").content) == before and len(before["content"]) == 100


def test_unlinked_mentions(owner):
    """文字里写了名字却没链接的地方：列得出来，正文和文本列都能一键换成链接。"""
    who = owner.database("人物", [{"id": "note", "name": "备注", "type": "text"}, {"id": "hid", "name": "内部", "type": "text", "config": {"restrict": "hidden"}}])
    zhang = owner.page("Art 张三丰", db_id=who)
    owner.page("提到的行", db_id=who, props={"note": "昨天 art 张三丰 来过，art 张三丰 又走了"})
    owner.page("无关", db_id=who, props={"note": "party张三丰、Art 张三"})
    code = owner.page("代码", markdown="```\nArt 张三丰\n```")
    doc = owner.page("日记", markdown="# 周一\n\n见到 **Art 张三丰 本人**，很高兴\n\n再见 Art 张三丰")
    linked = owner.page("链过的", markdown=f"[x](/p/{zhang}) Art 张三丰")
    got = {m["page"]["title"]: m for m in owner.get(f"/pages/{zhang}/mentions")}
    assert set(got) == {"提到的行", "代码", "日记"} and linked not in {m["page"]["id"] for m in got.values()}
    m = got["提到的行"]
    assert m["can"] and m["text"] == ["昨天 ", "art 张三丰", " 来过，art 张三丰 又走了"]
    assert m["prop"] == {"id": "note", "name": "备注", "linked": f"昨天 [[{zhang}]] 来过，art 张三丰 又走了"}
    owner.req("POST", f"/pages/{doc}/link-mention", json={"target": zhang})
    from app.db import read_session
    from app.ydoc import load_state, to_json
    with read_session() as db:
        body = to_json(load_state(db, doc))["content"]
    bold = [{"type": "bold"}]
    assert body[1]["content"] == [
        {"type": "text", "text": "见到 "}, {"type": "mention", "attrs": {"kind": "page", "id": zhang}}, {"type": "text", "text": " 本人", "marks": bold}, {"type": "text", "text": "，很高兴"}]
    assert body[2]["content"][0]["text"] == "再见 Art 张三丰"
    assert "mention_gone" in str(owner.req("POST", f"/pages/{code}/link-mention", 409, json={"target": zhang}))
    assert {m["page"]["title"] for m in owner.get(f"/pages/{zhang}/mentions")} == {"提到的行", "代码"}
    assert {b["page"]["id"] for b in owner.get(f"/pages/{zhang}/backlinks")} == {doc, linked}
    # 看不到的列、看不到的页面都不会从这里漏出去
    bob = owner.invite("mention-bob")
    owner.req("PUT", f"/pages/{who}/share", json={"principal": f"user:{bob.id}", "role": "view"})
    owner.page("藏着", db_id=who, props={"hid": "Art 张三丰"})
    seen = bob.get(f"/pages/{zhang}/mentions")
    assert [(m["page"]["title"], m["can"]) for m in seen] == [("提到的行", False)]
    bob.req("POST", f"/pages/{doc}/link-mention", 404, json={"target": zhang})
    one = owner.page("一", db_id=who)
    assert owner.get(f"/pages/{one}/mentions") == []


def test_position_keys_stay_short():
    """一条条往后、往前加几千条，或者反复批量追加，排序键都不会越来越长（以前 PostgreSQL 里追加一千多条就存不下了）。"""
    for start in ("V", "zzzy", "z" * 40 + "y", "0001", "az0k9ZZZZ"):
        a = b = start
        for _ in range(3000):
            n, m = pos_between(a, None), pos_between(None, b)
            assert n > a and m < b and n[-1] != "0" != m[-1] and m < pos_between(m, b) < b and a < pos_between(a, n) < n
            a, b = n, m
        assert len(a) <= len(start) + 6 and len(b) <= len(start) + 6
        for _ in range(200):
            s = pos_sequence(50, a)
            assert s == sorted(set(s)) and s[0] > a
            a = s[-1]
        assert len(a) <= len(start) + 12
    # 与前端 tests/ids.test.ts 里的结果一致
    assert [pos_between(*x) for x in (("V", None), (None, "V"), ("V0000z", None), ("zzV", None), (None, "001"), ("A", "C"), ("A", "B"))] == ["V00001", "Uzzzzz", "V00011", "zzV00001", "000zzzzz", "B", "AV"]


def test_merge_rows(owner):
    """合并重复条目：值合在一起、正文相接、链接改指过来；撤销后一切照旧，合并后新写的内容不丢。"""
    from app.db import read_session
    from app.models import PageMerge
    from app.ydoc import load_state, to_json
    opts = [{"id": "x", "name": "甲"}, {"id": "y", "name": "乙"}]
    d = owner.database("人物", [{"id": "tel", "name": "电话", "type": "phone"}, {"id": "memo", "name": "备注", "type": "text"}, {"id": "tag", "name": "标签", "type": "multi_select", "config": {"options": opts}},
                              {"id": "st", "name": "状态", "type": "select", "config": {"options": opts}}, {"id": "ok", "name": "熟", "type": "checkbox"}, {"id": "ref", "name": "认识", "type": "page_ref"}])
    ev = owner.database("活动")
    owner.tx({"op": "prop.create", "database_id": ev, "id": "who", "name": "参加", "type": "relation", "config": {"database_id": d}},
             {"op": "prop.create", "database_id": ev, "id": "hid", "name": "内部", "type": "text", "config": {"restrict": "hidden"}},
             {"op": "prop.create", "database_id": ev, "id": "duo", "name": "主持", "type": "relation", "config": {"database_id": d}},
             {"op": "prop.create", "database_id": d, "id": "back", "name": "主持过", "type": "relation", "config": {"database_id": ev, "mirror_id": "duo"}},
             {"op": "prop.update", "database_id": ev, "id": "duo", "set": {"config": {"mirror_id": "back"}}})
    a = owner.page("林小满", db_id=d, props={"memo": "同事", "tag": ["x"], "st": "x"}, markdown="第一段")
    b = owner.page("小满", db_id=d, icon="🌱", props={"tel": "123", "memo": "爱吃橙子", "tag": ["y", "x"], "st": "y", "ok": True, "ref": [a]}, markdown=f"第二段 [自己](/p/{a})")
    kid = owner.page("子页", parent_id=b)
    e1 = owner.page("聚餐", db_id=ev, props={"who": [b, a], "hid": f"找[[{b}]]", "duo": [b]})
    e2 = owner.page("爬山", db_id=ev, props={"who": [b]})
    doc = owner.page("日记", markdown=f"见了 [小满](/p/{b})。\n\n还有 [林小满](/p/{a})")
    owner.req("POST", f"/pages/{b}/discussions", json={"id": (talk := new_id()), "comment_id": new_id(), "body": [{"t": "text", "v": "嗯"}]})
    v = owner.boot()  # noqa: F841
    owner.tx({"op": "view.create", "database_id": ev, "id": (vid := new_id()), "name": "只看小满", "type": "table", "config": {"filter": {"value": [b]}}})

    page = lambda i: owner.get(f"/pages/{i}")["page"]  # noqa: E731
    def body(i):
        with read_session() as db:
            return to_json(load_state(db, i))["content"]
    view = lambda: next(x for x in owner.get(f"/pages/{ev}")["database"]["views"] if x["id"] == vid)["config"]["filter"]["value"]  # noqa: E731
    before = {i: page(i).get("props") for i in (a, b, e1, e2)}, body(a), body(doc)

    owner.tx({"op": "page.merge", "id": a, "from": [b]})
    p = page(a)
    assert p["title"] == "林小满" and p["icon"] == "🌱"
    assert p["props"] == {"tel": "123", "memo": "同事\n爱吃橙子", "tag": ["x", "y"], "st": "x", "ok": True, "back": [e1]}
    assert page(e1)["props"]["who"] == [a] and page(e1)["props"]["hid"] == f"找[[{a}]]" and a in page(e1)["props"]["duo"] and page(e2)["props"]["who"] == [a]
    assert "第一段" in str(body(a)) and "第二段" in str(body(a)) and b not in str(body(doc)).replace(f"'was': '{b}'", "").replace(f"was={b}", "")
    assert page(kid)["parent_id"] == a and [t["id"] for t in owner.get(f"/pages/{a}/discussions")] == [talk] and view() == [a]
    assert {x["page"]["id"] for x in owner.get(f"/pages/{a}/backlinks")} >= {doc, e1, e2} and page(b)["trashed_at"]
    owner.tx({"op": "page.merge", "id": a, "from": [b]})  # 断网重试
    with read_session() as db:
        assert db.query(PageMerge).filter_by(page_id=b).count() == 1

    owner.tx({"op": "page.props", "id": a, "set": {"tel": "456"}}, {"op": "page.props", "id": e2, "set": {"who": [a, b]}})  # 合并之后又改过
    owner.tx({"op": "page.unmerge", "id": a, "from": [b]})
    after = {i: page(i).get("props") for i in (a, b, e1, e2)}
    assert after[a] == {**before[0][a], "tel": "456"} and after[b] == before[0][b] and after[e1] == before[0][e1] and after[e2] == {"who": [a, b]}
    assert "icon" not in page(a) and body(a) == before[1] and body(doc) == before[2] and view() == [b]
    assert page(kid)["parent_id"] == b and [t["id"] for t in owner.get(f"/pages/{b}/discussions")] == [talk] and not page(b).get("trashed_at")
    owner.tx({"op": "page.unmerge", "id": a, "from": [b]})
    from app.db import write_session
    from app.ydoc import append_content, append_update
    with write_session() as db:  # 刚写下、还没整理出反向链接的正文
        append_update(db, doc, append_content(load_state(db, doc), [{"type": "paragraph", "content": [{"type": "mention", "attrs": {"kind": "page", "id": b}}]}]), owner.id)
    owner.tx({"op": "page.merge", "id": a, "from": [b]})  # 重做
    assert body(doc)[-1]["content"] == [{"type": "mention", "attrs": {"kind": "page", "id": a, "was": b}}]
    assert page(e1)["props"]["who"] == [a]

    # 权限：碰到他看不到或改不了的列、别的表的条目、没有权限的条目，都不许合并
    bob = owner.invite("merge-bob")
    owner.req("PUT", f"/pages/{d}/share", json={"principal": f"user:{bob.id}", "role": "content"})
    owner.tx({"op": "prop.update", "database_id": d, "id": "tel", "set": {"config": {"restrict": "locked"}}})
    c1, c2, c3 = owner.page("丙", db_id=d), owner.page("丙", db_id=d, props={"tel": "9"}), owner.page("丙", db_id=d)
    bob.tx({"op": "page.merge", "id": c1, "from": [c2]}, expect=403)
    bob.tx({"op": "page.merge", "id": c1, "from": [c3]})
    bob.tx({"op": "page.unmerge", "id": c1, "from": [c3]})
    owner.tx({"op": "page.merge", "id": c1, "from": [e1]}, expect=400)
    owner.tx({"op": "page.merge", "id": c1, "from": [c1]}, expect=400)
    bob.tx({"op": "page.merge", "id": e1, "from": [e2]}, expect=404)
    owner.tx({"op": "page.merge", "id": c1, "from": [c2, c3]})
    owner.tx({"op": "page.unmerge", "id": c1, "from": [c2, c3]})
    assert page(c1).get("props", {}) == {} and page(c2)["props"] == {"tel": "9"}


def test_backlinks_quote_the_sentence(owner):
    d = owner.database("书", [{"id": "note", "name": "笔记", "type": "text"}])
    a = owner.page("沙丘")
    say = lambda *c: {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "别的一段"}]}, {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": list(c)}]}]}]}  # noqa: E731
    to = {"type": "mention", "attrs": {"kind": "page", "id": a, "label": "旧名"}}
    body = owner.page("日记", content=say({"type": "text", "text": "昨晚读完了"}, to, {"type": "text", "text": "，很过瘾"}))
    bare = owner.page("清单", content=say(to))
    cell = row(owner, d, "读书会", note=f"下次聊[[{a}]]的结尾")
    got = {x["page"]["id"]: x.get("text") for x in owner.get(f"/pages/{a}/backlinks")}
    assert got == {body: ["昨晚读完了", "沙丘", "，很过瘾"], bare: None, cell: ["下次聊", "沙丘", "的结尾"]}
    # 两列都提到时取靠前的那一列，和存进去的先后、列 id 的长短都无关
    two = owner.database("摘抄", [{"id": "longer_id", "name": "甲", "type": "text"}, {"id": "b", "name": "乙", "type": "text"}])
    r = row(owner, two, "一条", b=f"乙里的[[{a}]]", longer_id=f"甲里的[[{a}]]")
    hit = next(x for x in owner.get(f"/pages/{a}/backlinks") if x["page"]["id"] == r)
    assert (hit["via"], hit["text"][0]) == (["甲", "乙"], "甲里的")


def test_backlinks(owner):
    a = owner.page("目标")
    b = owner.page("来源", content={"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "mention", "attrs": {"kind": "page", "id": a, "label": "目标"}}]}]})
    assert [x["page"]["id"] for x in owner.get(f"/pages/{a}/backlinks")] == [b]


# ── 评论、提醒 ───────────────────────────────────────────
def test_comments(owner, member):
    p = owner.page("评论页")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{member.id}", "role": "comment"})
    did = new_id()
    d = member.req("POST", f"/pages/{p}/discussions", json={"id": did, "quote": "引文", "body": [{"t": "text", "v": "看这里 "}, {"t": "user", "id": owner.id, "v": "owner"}]})
    cid = d["comments"][0]["id"]
    owner.req("POST", f"/comments/{cid}/react", json={"emoji": "👍"})
    owner.req("PUT", f"/comments/{cid}", 403, json={"body": [{"t": "text", "v": "篡改"}]})
    d = owner.req("POST", f"/discussions/{did}/comments", json={"body": [{"t": "text", "v": "收到"}]})
    assert len(d["comments"]) == 2 and d["comments"][0]["reactions"] == {"👍": [owner.id]}
    assert any(n["type"] == "mention" and n["data"].get("discussion_id") == did for n in owner.get(f"/workspaces/{owner.ws}/inbox")["items"])
    assert member.req("PUT", f"/discussions/{did}/resolve", json={"resolved": True})["resolved_at"]


def test_mute_discussion(owner, member):
    p = owner.page("吵闹的页面")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{member.id}", "role": "comment"})
    did, text = new_id(), {"body": [{"t": "text", "v": "话"}]}
    member.req("POST", f"/pages/{p}/discussions", json={"id": did, **text})
    count = lambda kind: sum(n["type"] == kind and n["page_id"] == p for n in owner.get(f"/workspaces/{owner.ws}/inbox")["items"])  # noqa: E731
    owner.req("PUT", f"/discussions/{did}/mute", json={"muted": True})
    owner.req("PUT", f"/discussions/{did}/mute", json={"muted": True})
    assert [d["muted"] for d in owner.get(f"/pages/{p}/discussions")] == [True] and [d["muted"] for d in member.get(f"/pages/{p}/discussions")] == [False]
    member.req("POST", f"/discussions/{did}/comments", json=text)
    assert count("reply") == 0
    member.req("POST", f"/discussions/{did}/comments", json={"body": [{"t": "user", "id": owner.id, "v": "owner"}]})
    assert count("mention") == 1  # 点名仍然通知
    owner.req("PUT", f"/discussions/{did}/mute", json={"muted": False})
    member.req("POST", f"/discussions/{did}/comments", json=text)
    assert count("reply") == 1


def test_custom_emoji(owner, member, outsider):
    def up(u, name="Party Blob.png", mime="image/png"):
        return u.req("POST", "/files", files={"file": (name, b"\x89PNG fake", mime)}, data={"workspace_id": owner.ws})
    f, path = up(member), f"/workspaces/{owner.ws}/emojis"
    owner.req("POST", path, 400, json={"name": "偷", "file_id": f["id"]})  # 不能拿别人的文件当表情，否则等于替他公开
    member.req("POST", path, 400, json={"name": "字", "file_id": up(member, "a.txt", "text/plain")["id"]})
    outsider.req("GET", f["url"][4:], 404)
    e = member.req("POST", path, json={"name": " Party Blob: ", "file_id": f["id"]})
    assert e["name"] == "party_blob" and [x["id"] for x in owner.boot()["emojis"]] == [e["id"]]
    member.req("POST", path, 409, json={"name": "party blob", "file_id": f["id"]})
    outsider.req("GET", f["url"][4:])  # 公开页面里要能显示
    p = owner.page("表情页")
    d = owner.req("POST", f"/pages/{p}/discussions", json={"id": new_id(), "body": [{"t": "text", "v": "好"}]})
    c = d["comments"][0]["id"]
    assert owner.req("POST", f"/comments/{c}/react", json={"emoji": e["url"]})["comments"][0]["reactions"] == {e["url"]: [owner.id]}
    owner.req("POST", f"/comments/{c}/react", 400, json={"emoji": "/api/files/other/file.png"})
    outsider.req("DELETE", f"{path}/{e['id']}", 404)
    owner.req("DELETE", f"{path}/{e['id']}")
    assert owner.boot()["emojis"] == []
    outsider.req("GET", f["url"][4:])  # 已经用过的地方照常显示
    from app import render
    doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "mention", "attrs": {"kind": "emoji", "id": e["url"], "label": e["name"]}}]}]}
    assert render.to_markdown(doc).strip() == ":party_blob:" and render.to_text(doc).strip() == ":party_blob:"
    assert f'src="{e["url"]}"' in render.to_html(doc)


def test_reminders(owner):
    d = owner.database("提醒库", [{"id": "d", "name": "日期", "type": "date"}])
    r = row(owner, d, "开会", d={"start": "2099-01-01T09:00:00.000Z", "remind": "1h"})
    with write_session() as db:
        from sqlalchemy import select
        m = db.scalars(select(Reminder).where(Reminder.page_id == r)).one()
        assert m.remind_at == 4070937600000  # 2099-01-01T08:00Z
        m.remind_at = 1
    jobs.send_reminders()
    jobs.send_reminders()
    assert len([n for n in owner.get(f"/workspaces/{owner.ws}/inbox")["items"] if n["type"] == "reminder" and n["page_id"] == r]) == 1


# ── 文件、导入导出 ───────────────────────────────────────
def test_files(owner, outsider):
    p = owner.page("文件页")
    png = io.BytesIO()
    from PIL import Image
    Image.new("RGB", (900, 600), "red").save(png, "PNG")
    f = owner.req("POST", "/files", files={"file": ("图 片.png", png.getvalue())}, data={"workspace_id": owner.ws, "page_id": p})
    assert owner.http.get(f["url"]).content == png.getvalue()
    assert owner.http.get(f["url"] + "?w=300").headers["content-type"] == "image/webp"
    assert outsider.http.get(f["url"]).status_code == 404
    evil = owner.req("POST", "/files", files={"file": ("x.html", b"<script>alert(1)</script>")}, data={"workspace_id": owner.ws})
    r = owner.http.get(evil["url"])
    assert "attachment" in r.headers["content-disposition"] and "sandbox" in r.headers["content-security-policy"]
    # 同样的图也贴在别的页面、别的行里：原来的页面删了也不能动它
    kept = [owner.req("POST", "/files", files={"file": (f"{i}.txt", str(i).encode())}, data={"workspace_id": owner.ws, "page_id": p}) for i in range(3)]
    owner.page("引用", markdown=f"![图]({kept[0]['url']})")
    d = owner.database("引用库", [{"id": "f", "name": "文件", "type": "files"}])
    row(owner, d, "一行", f=[{"name": "1.txt", "url": kept[1]["url"]}])
    owner.page("封面", cover=kept[2]["url"])
    owner.tx({"op": "page.trash", "id": p}, {"op": "page.purge", "id": p})
    jobs.sweep_files()
    assert owner.http.get(f["url"]).status_code == 404
    assert [owner.http.get(k["url"]).status_code for k in kept] == [200] * 3


def test_history_thinning(owner):
    """近几天的历史版本全留，更早的每天只留最后一个。"""
    p = owner.page("常改的页")
    day, today = 86_400_000, now() // 86_400_000 * 86_400_000 - time.localtime().tm_gmtoff * 1000  # 服务器所在时区的零点
    at = [today - 20 * day + h * 3_600_000 for h in (1, 9, 23)] + [today - 19 * day + 3_600_000] + [today - 2 * day + h * 3_600_000 for h in (1, 9)]
    with write_session() as db:
        db.execute(delete(PageVersion).where(PageVersion.page_id == p))
        db.add_all(PageVersion(id=new_id(), page_id=p, title="t", props={}, state=b"x", created_by=owner.id, created_at=t) for t in at)
    left = lambda: sorted(v["created_at"] for v in owner.get(f"/pages/{p}/versions"))
    owner.req("PATCH", "/admin/settings", json={"history_full_days": 0})
    jobs.thin_history()
    assert left() == at
    owner.req("PATCH", "/admin/settings", json={"history_full_days": 7})
    jobs.thin_history()
    assert left() == at[2:]


def test_export_import_roundtrip(owner):
    root = owner.page("手册/总览", icon="📘", markdown="介绍 **重点**\n\n- [x] 做完")
    owner.page("章节", parent_id=root, markdown="## 小节\n\n正文")
    d = owner.database("清单", [{"id": "s", "name": "状态", "type": "select", "config": {"options": [{"id": "a", "name": "进行中"}]}}], parent_id=root)
    owner.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "=危险公式", "props": {"s": "a"}, "markdown": "行内正文"})
    z = owner.http.get(f"/api/pages/{root}/export?format=md&subpages=true")
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert "手册 总览.md" in names and "手册 总览/章节.md" in names and "手册 总览/清单.csv" in names
    assert "'=危险公式" in zipfile.ZipFile(io.BytesIO(z.content)).read("手册 总览/清单.csv").decode("utf-8-sig")
    res = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("a.zip", z.content))])
    assert len(res["pages"]) == 1
    new = res["pages"][0]
    kids = {p["title"]: p for p in owner.boot()["pages"] if p.get("parent_id") == new}
    assert set(kids) == {"章节", "清单"} and kids["清单"]["kind"] == "database"
    assert "- [x] 做完" in owner.get(f"/pages/{new}/markdown")["markdown"]
    html = owner.http.get(f"/api/pages/{root}/export?format=html&subpages=true")
    assert "<strong>重点</strong>" in zipfile.ZipFile(io.BytesIO(html.content)).read("手册 总览.html").decode()


def _docx(body: str, **parts: str | bytes) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel = lambda i, k, t, x="": f'<Relationship Id="{i}" Type="{base}/{k}" Target="{t}"{x}/>'  # noqa: E731
    rels = lambda s: f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{s}</Relationships>'  # noqa: E731
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("_rels/.rels", rels(rel("r1", "officeDocument", "word/document.xml")))
        z.writestr("word/_rels/document.xml.rels", rels(rel("s", "styles", "styles.xml") + rel("n", "numbering", "numbering.xml") + rel("f", "footnotes", "footnotes.xml") + rel("img", "image", "media/p.png") + rel("web", "hyperlink", "https://example.com", ' TargetMode="External"') + rel("bad", "hyperlink", "javascript:alert(1)", ' TargetMode="External"')))
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")
        for k, v in parts.items():
            z.writestr({"png": "word/media/p.png"}.get(k, f"word/{k}.xml"), v if isinstance(v, bytes) else f"<w:{k} {ns}>{v}</w:{k}>")
    return buf.getvalue()


def test_import_word(owner):
    """Word：标题编号、列表、合并单元格、公式、图片、脚注、修订、目录都要对；坏文件给出明确的错误。"""
    from app.db import read_session
    from app.ydoc import load_state, to_json
    p = lambda s, pr="": f"<w:p>{f'<w:pPr>{pr}</w:pPr>' if pr else ''}{s}</w:p>"  # noqa: E731
    r = lambda s, pr="": f"<w:r>{f'<w:rPr>{pr}</w:rPr>' if pr else ''}<w:t>{s}</w:t></w:r>"  # noqa: E731
    li = lambda n, lvl=0: f'<w:numPr><w:ilvl w:val="{lvl}"/><w:numId w:val="{n}"/></w:numPr>'  # noqa: E731
    tc = lambda s, pr="": f"<w:tc><w:tcPr>{pr}</w:tcPr>{p(r(s)) if s else p('')}</w:tc>"  # noqa: E731
    lvl = lambda i, f, t: f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{f}"/><w:lvlText w:val="{t}"/></w:lvl>'  # noqa: E731
    body = "".join([
        p(r("研究計画"), '<w:pStyle w:val="t"/>'), p(r("目录项"), '<w:pStyle w:val="toc"/>'), p(r("目录项二"), '<w:pStyle w:val="toc"/>'),
        p(r("绪论"), '<w:pStyle w:val="1"/>'), p(r("背景", "<w:b/>"), '<w:pStyle w:val="2"/>'), p(r("方法"), '<w:pStyle w:val="1"/>'), p(r("数据"), '<w:pStyle w:val="2"/>'),
        p(r("CO") + r("2", '<w:vertAlign w:val="subscript"/>') + r("很", '<w:b w:val="0"/>') + r("重要", "<w:b/>") + '<w:del><w:r><w:delText>删掉的</w:delText></w:r></w:del><w:ins>' + r("补上的") + '</w:ins><w:hyperlink r:id="web">' + r("网址") + '</w:hyperlink><w:hyperlink r:id="bad">' + r("坏链接") + '</w:hyperlink><w:r><w:footnoteReference w:id="2"/></w:r>'),
        p("<m:oMath><m:f><m:num><m:r><m:t>α+1</m:t></m:r></m:num><m:den><m:r><m:t>n</m:t></m:r></m:den></m:f></m:oMath>"),
        p(r("甲"), li(5)), p(r("甲一"), li(6, 1)), p(""), p(r("乙"), li(5)), p(r("步骤一"), li(7)), p(r("说明")), p(r("步骤二"), li(7)),
        '<w:tbl><w:tblPr><w:tblLook w:val="0020"/></w:tblPr><w:tr>' + tc("合", '<w:gridSpan w:val="2"/>') + tc("丙") + "</w:tr><w:tr>" + tc("竖", '<w:vMerge w:val="restart"/>') + tc("1") + tc("2") + "</w:tr><w:tr>" + tc("", "<w:vMerge/>") + tc("3") + tc("4") + "</w:tr></w:tbl>",
        p('<w:r><w:drawing><a:blip r:embed="img"/></w:drawing></w:r>'), p(r("居中"), '<w:jc w:val="center"/>')])
    style = lambda i, n, x="": f'<w:style w:type="paragraph" w:styleId="{i}"><w:name w:val="{n}"/><w:pPr>{x}</w:pPr></w:style>'  # noqa: E731
    parts = {"styles": style("t", "Title") + style("toc", "toc 1") + style("1", "heading 1", '<w:numPr><w:numId w:val="9"/></w:numPr>') + style("2", "heading 2", '<w:numPr><w:ilvl w:val="1"/><w:numId w:val="9"/></w:numPr>'),
             "numbering": f'<w:abstractNum w:abstractNumId="0">{lvl(0, "bullet", "·")}{lvl(1, "bullet", "·")}</w:abstractNum><w:abstractNum w:abstractNumId="1">{lvl(0, "decimal", "%1.")}</w:abstractNum><w:abstractNum w:abstractNumId="2">{lvl(0, "decimal", "第%1章")}{lvl(1, "decimal", "%1.%2")}</w:abstractNum>'
                          + "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="{a}"/></w:num>' for n, a in ((5, 0), (6, 0), (7, 1), (9, 2))),
             "footnotes": f'<w:footnote w:id="2">{p(r(" 出处"))}</w:footnote>', "png": b"\x89PNG\r\n\x1a\nzz"}
    send = lambda name, data, expect=200: owner.req("POST", f"/workspaces/{owner.ws}/import", expect, files=[("upload", (name, data))])  # noqa: E731
    pid = send("草稿.docx", _docx(body, **parts))["pages"][0]
    assert owner.get(f"/pages/{pid}")["page"]["title"] == "研究計画"
    with read_session() as db:
        c = to_json(load_state(db, pid))["content"]
    text = lambda n: n.get("text", "") + "".join(text(x) for x in n.get("content", ()))  # noqa: E731
    assert [n["type"] for n in c] == ["toc", "heading", "heading", "heading", "heading", "paragraph", "paragraph", "bulletList", "orderedList", "paragraph", "orderedList", "table", "image", "paragraph", "horizontalRule", "paragraph"]
    assert [text(n) for n in c[1:5]] == ["第1章 绪论", "1.1 背景", "第2章 方法", "2.1 数据"] and "marks" not in str(c[2])
    assert text(c[5]) == "CO₂很重要补上的网址坏链接[1]" and "javascript" not in str(c) and "example.com" in str(c[5])
    assert c[6]["content"][0]["attrs"]["latex"] == "\\frac{\\alpha+1}{n}"
    assert [text(x) for x in c[7]["content"]] == ["甲甲一", "乙"] and c[10]["attrs"]["start"] == 2
    rows = c[11]["content"]
    assert [len(x["content"]) for x in rows] == [2, 3, 2] and rows[0]["content"][0]["attrs"] == {"colspan": 2} and rows[1]["content"][0]["attrs"] == {"rowspan": 2} and rows[0]["content"][0]["type"] == "tableHeader"
    assert c[12]["attrs"]["src"].startswith("/") and c[13]["attrs"]["align"] == "center" and text(c[15]) == "[1] 出处"
    send("坏.docx", b"not a zip", 400)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "aaa">]><x>&a;</x>')
    send("炸弹.docx", bomb.getvalue(), 400)


def test_import_evernote(owner):
    """Evernote：笔记本变成数据库，标签、时间、待办、附件都在。"""
    import base64
    import hashlib
    from app.db import read_session
    from app.ydoc import load_state, to_json
    png, pdf = b"\x89PNG\r\n\x1a\nzz", b"%PDF-1.4 zz"
    res = lambda d, mime, name: f"<resource><data encoding='base64'>{base64.b64encode(d).decode()}</data><mime>{mime}</mime><resource-attributes><file-name>{name}</file-name></resource-attributes></resource>"  # noqa: E731
    body = f'<?xml version="1.0"?><!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd"><en-note><div>开头 <b>重点</b></div><div><en-todo checked="true"/>买菜</div><div><en-todo/>做饭</div><en-media type="image/png" hash="{hashlib.md5(png).hexdigest()}"/></en-note>'
    enex = f"""<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE en-export SYSTEM "http://xml.evernote.com/pub/evernote-export4.dtd"><en-export>
      <note><title>第一条</title><content><![CDATA[{body}]]></content><created>20240102T030405Z</created><tag>生活</tag><tag>计划</tag><note-attributes><source-url>https://example.com/a</source-url></note-attributes>{res(png, "image/png", "图 1.png")}{res(pdf, "application/pdf", "说明.pdf")}</note>
      <note><title>第二条</title><content><![CDATA[<en-note><div>只有字</div></en-note>]]></content><created>20240103T000000Z</created><tag>生活</tag></note></en-export>""".encode()
    send = lambda d, expect=200: owner.req("POST", f"/workspaces/{owner.ws}/import", expect, files=[("upload", ("我的笔记.enex", d))])  # noqa: E731
    did = send(enex)["pages"][0]
    d = owner.get(f"/databases/{did}")
    assert d["page"]["title"] == "我的笔记" and [x["title"] for x in d["rows"]] == ["第一条", "第二条"]
    names = {o["id"]: o["name"] for x in d["props"] if x["id"] == "tags" for o in x["config"]["options"]}
    first = d["rows"][0]
    assert [names[i] for i in first["props"]["tags"]] == ["生活", "计划"] and first["props"]["created"]["start"].startswith("2024-01-02T") and first["props"]["source"] == "https://example.com/a"
    with read_session() as db:
        c = to_json(load_state(db, first["id"]))["content"]
    assert [n["type"] for n in c] == ["paragraph", "taskList", "image", "file"] and [x["attrs"]["checked"] for x in c[1]["content"]] == [True, False]
    assert c[2]["attrs"]["src"].startswith("/") and c[3]["attrs"]["name"] == "说明.pdf" and c[3]["attrs"]["size"] == len(pdf)
    send(b'<!DOCTYPE x [<!ENTITY a "b">]><en-export>&a;</en-export>', 400)


def test_notion_zip(owner):
    a, b, r = "0" * 31 + "1", "0" * 31 + "2", "0" * 31 + "3"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"主页 {a}.md", f"# 主页\n\n[任务表](%E4%B8%BB%E9%A1%B5%20{a}/%E4%BB%BB%E5%8A%A1%20{b}.csv)\n\n<aside>\n💡 提示\n\n</aside>\n")
        z.writestr(f"主页 {a}/任务 {b}.csv", "\ufeffName,Tags\n写代码,\"a, b\"\n")
        z.writestr(f"主页 {a}/任务 {b}/写代码 {r}.md", "# 写代码\n\nTags: a, b\n\n正文在此\n")
    res = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("n.zip", buf.getvalue()))])
    ps = owner.boot()["pages"]
    home = next(p for p in ps if p["id"] == res["pages"][0])
    task = next(p for p in ps if p.get("parent_id") == home["id"])
    assert (home["title"], task["title"], task["kind"]) == ("主页", "任务", "database")
    item = next(iter(rows(owner, task["id"]).values()))
    assert item["title"] == "写代码" and "正文在此" in owner.get(f"/pages/{item['id']}/markdown")["markdown"]
    js = ydoc.to_json(owner.get(f"/docs/{home['id']}").content)
    assert js["content"][0]["type"] == "pageLink" and js["content"][0]["attrs"]["pageId"] == task["id"] and js["content"][1]["type"] == "callout"


def test_notion_new_layout(owner):
    """新版导出：文件名带 ID、文件夹不带，外面再套一层 zip。"""
    a, b, r = "0" * 31 + "4", "0" * 31 + "5", "0" * 31 + "6"
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr(f"手册 {a}.md", "# 手册\n\n正文\n")
        z.writestr(f"手册/任务库 {b}.csv", "\ufeff名称,Status,Tags,单价\n修登录,进行中,\"前端, 紧急\",¥12.50\n写文档,已完成,前端,¥8\n")
        z.writestr(f"手册/任务库 {b}_all.csv", "\ufeff名称,Status,Tags,单价\n修登录,进行中,\"前端, 紧急\",¥12.50\n写文档,已完成,前端,¥8\n归档的,未开始,,\n")
        z.writestr(f"手册/任务库/修登录 {r}.md", "# 修登录\n\nStatus: 进行中\n\n先复现\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ExportBlock-Part-1.zip", inner.getvalue())
    res = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("n.zip", buf.getvalue()))])
    ps = owner.boot()["pages"]
    kids = [p for p in ps if p.get("parent_id") == res["pages"][0]]
    assert [(p["title"], p["kind"]) for p in kids] == [("任务库", "database")]
    d = owner.get(f"/databases/{kids[0]['id']}")
    props = {p["name"]: p for p in d["props"]}
    assert (props["名称"]["type"], props["Status"]["type"], props["Tags"]["type"], props["单价"]["config"]) == ("title", "status", "multi_select", {"format": "CNY"})
    assert {o["name"]: o["group"] for o in props["Status"]["config"]["options"]} == {"进行中": "doing", "已完成": "done", "未开始": "todo"}
    items = {x["title"]: x for x in d["rows"]}
    assert set(items) == {"修登录", "写文档", "归档的"} and "先复现" in owner.get(f"/pages/{items['修登录']['id']}/markdown")["markdown"]


# ── 公开 API ─────────────────────────────────────────────
def test_public_api(owner):
    d = owner.database("API库", [{"id": "s", "name": "状态", "type": "select", "config": {"options": []}}])
    ro = owner.req("POST", f"/workspaces/{owner.ws}/tokens", json={"name": "ro", "readonly": True})["token"]
    rw = owner.req("POST", f"/workspaces/{owner.ws}/tokens", json={"name": "rw"})["token"]
    c = TestClient(app)
    H = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
    body = {"database_id": d, "properties": {"名称": "由 API 创建", "状态": "新选项"}, "markdown": "## 标题"}
    assert c.post("/api/v1/pages", json=body, headers=H(ro)).status_code == 403
    r = c.post("/api/v1/pages", json=body, headers=H(rw)).json()
    assert r["properties"]["状态"] == "新选项"
    q = c.post(f"/api/v1/databases/{d}/query", json={"filter": {"状态": "新选项"}}, headers=H(ro)).json()
    assert [x["id"] for x in q["results"]] == [r["id"]]
    assert c.get(f"/api/v1/pages/{r['id']}", headers=H("bad")).status_code == 401


def test_ssrf_guard(owner):
    for u in ("http://127.0.0.1:22/", "http://localhost/", "http://169.254.169.254/latest", "http://[::1]/", "http://10.0.0.1/"):
        assert owner.get("/unfurl", params={"url": u}) == {"url": u}


def test_admin_settings(owner, member):
    member.get("/admin/settings", 403)
    owner.req("PATCH", "/admin/settings", json={"allow_signup": False})
    c = TestClient(app, headers={"X-Gotion": "1"})
    assert c.post("/api/auth/register", json={"email": "late@example.com", "name": "late", "password": "password-123"}).json()["code"] == "signup_closed"
    owner.req("PATCH", "/admin/settings", json={"allow_signup": True, "trash_days": -5})
    assert owner.get("/admin/settings")["values"]["trash_days"] == 0
    owner.req("PATCH", "/admin/settings", json={"trash_days": 30})


def test_member_removal(owner):
    u = owner.invite("temp")
    p = owner.page("共享给 temp")
    owner.req("PUT", f"/pages/{p}/share", json={"principal": f"user:{u.id}", "role": "edit"})
    owner.req("DELETE", f"/workspaces/{owner.ws}/members/{u.id}")
    u.get(f"/workspaces/{owner.ws}/boot", 404)
    u.get(f"/pages/{p}", 404)
    owner.req("DELETE", f"/workspaces/{owner.ws}/members/{owner.id}", 400)


def test_copy_public_to_workspace(owner, outsider):
    p = owner.page("模板页", markdown="内容")
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "tpl"})
    outsider.req("POST", f"/pages/{p}/copy-to", 403, json={"workspace_id": outsider.ws})
    owner.req("PUT", f"/pages/{p}/publish", json={"enabled": True, "slug": "tpl", "allow_duplicate": True})
    nid = outsider.req("POST", f"/pages/{p}/copy-to", json={"workspace_id": outsider.ws})["id"]
    assert outsider.get(f"/pages/{nid}")["page"]["workspace_id"] == outsider.ws
    with read_session() as db:
        assert db.get(Page, nid).created_by == outsider.id


def test_resync_after_listener_gap(owner):
    """和数据库断开过一阵，期间别的进程发的事件收不到：要断开在线的人，让他们重连后重新拉取。"""
    with owner.http.websocket_connect(f"/api/ws?workspace={owner.ws}&client=gap") as w:
        w.send_text('{"t":"ping"}')
        assert _recv(w, typ="pong")
        if config.IS_SQLITE:
            events._gap()
        else:
            with write_session() as db:
                assert db.scalar(text("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE query ILIKE 'LISTEN%'"))
        while (m := w.receive())["type"] != "websocket.close":
            pass
        assert m["code"] == 1012


def test_database_outage_is_503(owner, monkeypatch):
    """数据库暂时用不了要回 503，前端据此把改动留在队列里；语句本身的错误不能算，否则会永远重试。"""
    def fail(msg):
        def boom(*_):
            raise OperationalError("SELECT 1", {}, sqlite3.OperationalError(msg) if config.IS_SQLITE else psycopg.OperationalError(msg))
        return boom
    monkeypatch.setattr("app.deps.security.user_from_token", fail("database is locked"))
    assert owner.http.get("/api/boot").status_code == 503
    assert not unavailable(ProgrammingError("SELECT", {}, Exception("syntax error")))
    if config.IS_SQLITE:
        assert not unavailable(OperationalError("SELECT", {}, sqlite3.OperationalError("too many SQL variables")))
    else:
        assert not unavailable(OperationalError("SELECT", {}, psycopg.errors.QueryCanceled()))
        assert unavailable(OperationalError("SELECT", {}, psycopg.errors.DeadlockDetected()))


@pytest.mark.skipif(not config.IS_SQLITE, reason="PostgreSQL 用自己的备份工具")
def test_backup_restore(owner, member, tmp_path):
    """每天一份、过期清理；备份还在时附件不真删；换回备份后数据和附件都在。"""
    import os
    import shutil
    import subprocess
    import sys
    import time
    from app import backup, files
    member.get("/admin/backups", 403)
    member.req("POST", "/admin/backups", 403)
    pid = owner.page("备份之前就有")
    f = owner.http.post("/api/files", files={"file": ("a.txt", b"keep me " + pid.encode())}, data={"workspace_id": owner.ws, "page_id": pid}).json()
    owner.tx({"op": "page.update", "id": pid, "set": {"cover": f["url"]}})
    r = owner.req("POST", "/admin/backups")
    assert r["last"]["error"] is None and r["items"][0]["size"] > 0
    name = r["items"][0]["name"]
    n = len(r["items"])
    backup.daily()  # 刚备份过，今天不再来一次
    assert len(owner.get("/admin/backups")["items"]) == n
    # 彻底删除：记录没了，内容先留着
    with read_session() as db:
        sha = db.get(File, f["id"]).sha256
    owner.tx({"op": "page.trash", "id": pid})
    owner.tx({"op": "page.purge", "id": pid})
    jobs.sweep_files()
    backup.release()
    assert owner.http.get(f["url"]).status_code == 404 and files.blob_path(sha).exists()
    # 换回备份：在单独的目录里跑命令，和真的恢复一样
    data = tmp_path / "data"
    shutil.copytree(config.FILES_DIR, data / "files")
    (data / "gotion.db").write_bytes(b"not a database" * 1000)
    env = {**os.environ, "GOTION_DATA_DIR": str(data)}
    run = lambda *a: subprocess.run([sys.executable, "main.py", "restore", *a], cwd=config.BACKEND_DIR, env=env, capture_output=True, text=True)
    assert run().returncode == 1 and run(str(tmp_path / "none.db")).returncode == 1
    (tmp_path / "bad.db").write_bytes((config.BACKUP_DIR / name).read_bytes()[:200_000])
    assert "不是完好的" in run(str(tmp_path / "bad.db")).stdout
    out = run(str(config.BACKUP_DIR / name))
    assert out.returncode == 0 and "读不完整" in out.stdout and "找不到" not in out.stdout, out.stdout + out.stderr
    with contextlib.closing(sqlite3.connect(data / "gotion.db")) as c:
        assert c.execute("SELECT title FROM pages WHERE id=?", (pid,)).fetchone() == ("备份之前就有",)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("SELECT count(*) FROM pages").fetchone()
        assert "还在运行" in run(str(config.BACKUP_DIR / name)).stdout  # 开着的时候不许换
    assert "恢复前的数据存成了" in run(str(config.BACKUP_DIR / name)).stdout
    # 旧备份过期：超出份数又超过天数的才删；没有备份提到的附件跟着真正删掉
    for i in range(12):
        os.replace(config.BACKUP_DIR / name, config.BACKUP_DIR / "x") if i == 0 else None
        shutil.copy(config.BACKUP_DIR / "x", config.BACKUP_DIR / f"gotion-202001{i + 1:02d}-000000.db")
    for x in backup.entries():
        if not x["name"].startswith("gotion-2020"):
            (config.BACKUP_DIR / x["name"]).unlink()
    owner.req("PATCH", "/admin/settings", json={"backup_days": 5})
    time.sleep(1.1)
    backup.daily()
    assert [x["name"][7:15] for x in backup.entries()][1:] == ["20200112", "20200111", "20200110", "20200109"]
    for x in backup.entries()[1:]:
        (config.BACKUP_DIR / x["name"]).unlink()
    os.utime(backup.HELD / sha, (1, 1))
    backup.release()
    assert not files.blob_path(sha).exists() and not (backup.HELD / sha).exists()
    # 失败要看得见
    real, backup.shutil.disk_usage = shutil.disk_usage, lambda _: shutil._ntuple_diskusage(10, 9, 1)
    try:
        assert owner.http.post("/api/admin/backups").json()["code"] == "backup_no_space"
    finally:
        shutil.disk_usage = real
    assert owner.get("/admin/backups")["last"]["space"][1] == 1


def test_positions_stay_short(owner):
    """一直往同一处插入，排序键会变长；整理之后变短，顺序一条不差。"""
    d = owner.database("总插在第二行", [])
    ids = [new_id(), new_id()]
    a, b = "V", "W"
    ops = [{"op": "page.create", "id": ids[0], "db_id": d, "title": "头", "position": a}, {"op": "page.create", "id": ids[1], "db_id": d, "title": "尾", "position": b}]
    for i in range(500):
        b = pos_between(a, b)
        ids.insert(1, new_id())
        ops.append({"op": "page.create", "id": ids[1], "db_id": d, "title": str(i), "position": b})
    owner.tx(*ops)
    assert len(b) > 80
    jobs.tidy_positions()
    with read_session() as db:
        rows = db.execute(select(Page.id, Page.position).where(Page.db_id == d).order_by(Page.position, Page.id)).all()
    assert [r.id for r in rows] == ids and max(len(r.position) for r in rows) < 32 and len({r.position for r in rows}) == len(ids)


def test_link_graph(owner, member, outsider):
    """关系图：正文链接、文字格里的链接、双向关联都算；看不到的页面和列不出现。"""
    a, b = owner.database("图-书", []), owner.database("图-人", [])
    owner.tx({"op": "prop.create", "database_id": a, "id": "au", "name": "作者", "type": "relation", "config": {"database_id": b, "mirror_id": "bk"}},
             {"op": "prop.create", "database_id": b, "id": "bk", "name": "书", "type": "relation", "config": {"database_id": a, "mirror_id": "au"}},
             {"op": "prop.create", "database_id": a, "id": "tx", "name": "备注", "type": "text"}, {"op": "prop.create", "database_id": a, "id": "hid", "name": "内情", "type": "page_ref"})
    lu = row(owner, b, "鲁迅")
    note, secret = owner.page("读书笔记"), owner.page("内情页")
    book = row(owner, a, "呐喊", au=[lu], tx=f"见 [[{note}]]", hid=[secret])
    far = owner.page("更远的一页", markdown=f"[笔记](/p/{note})")
    names = lambda g: {n["title"] for n in g["nodes"]}
    g = lambda u, **q: u.get(f"/workspaces/{owner.ws}/graph", params=q)
    one = g(owner, root=book, depth=1)
    assert names(one) == {"呐喊", "鲁迅", "读书笔记", "内情页"} and next(n for n in one["nodes"] if n["id"] == book)["n"] == 3
    assert "更远的一页" in names(g(owner, root=book, depth=2))
    assert {"呐喊", "鲁迅"} <= names(g(owner, root=lu, depth=1)) and names(g(owner, root=b, depth=1)) >= {"图-人", "鲁迅", "呐喊"}
    whole = g(owner)
    assert {"呐喊", "鲁迅", "更远的一页"} <= names(whole) and [book, note] in whole["edges"] and whole["dbs"][a]["title"] == "图-书"
    assert {far, note} <= {n["id"] for n in whole["nodes"]}
    # 私人页面别人看不到；共享了书表的人看不到隐藏列里的链接
    assert names(g(member)).isdisjoint({"呐喊", "鲁迅", "内情页"})
    member.get(f"/workspaces/{owner.ws}/graph", 404, params={"root": book})
    outsider.get(f"/workspaces/{owner.ws}/graph", 404)
    for x in (a, b, secret, note):
        owner.req("PUT", f"/pages/{x}/share", json={"principal": f"user:{member.id}", "role": "content"})
    assert "内情页" in names(g(member, root=book, depth=1))
    owner.tx({"op": "prop.update", "database_id": a, "id": "hid", "set": {"config": {"restrict": "hidden"}}})
    assert names(g(member, root=book, depth=1)) == {"呐喊", "鲁迅", "读书笔记"}
    owner.tx({"op": "prop.update", "database_id": a, "id": "au", "set": {"config": {"database_id": b, "mirror_id": "bk", "restrict": "hidden"}}}, {"op": "prop.update", "database_id": b, "id": "bk", "set": {"config": {"database_id": a, "mirror_id": "au", "restrict": "hidden"}}})
    assert names(g(member, root=book, depth=1)) == {"呐喊", "读书笔记"} and names(g(member, root=lu, depth=1)) == {"鲁迅"}
    owner.tx({"op": "page.trash", "id": note})
    assert "读书笔记" not in names(g(owner, root=book, depth=1))


def test_image_crop_render():
    """裁过的图片导出成网页也是裁过的样子；值不对就当没裁，也拼不进别的样式。"""
    from app import render

    def html(crop):
        return render.to_html({"type": "doc", "content": [{"type": "image", "attrs": {"src": "https://a.test/x.png", "caption": "图", "crop": crop}}]})
    good = {"x": 0.5, "y": 0, "w": 0.5, "h": 1, "r": 1, "px": 200}
    out = html(good)
    assert "width:200px" in out and "left:-100.000%" in out and out.count("<div") == out.count("</div>") == 1 and "<figcaption>图" in out
    for bad in (None, "x", [], {**good, "w": 0}, {**good, "x": 0.9}, {**good, "r": float("nan")}, {**good, "px": '1px"><script>'}, {**good, "h": None}):
        assert html(bad) == html(None) and "overflow" not in html(bad)


def _zip(**files) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def _doc(pid):
    with read_session() as db:
        return ydoc.to_json(ydoc.load_state(db, pid))["content"]


def test_import_obsidian(owner):
    """整个 Obsidian 库搬进来：双链、别名、附件、属性区都接得上。"""
    png = __import__("base64").b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
    z = _zip(**{
        "我的库/.obsidian/app.json": "{}", "我的库/.obsidian/plugins/x/README.md": "# 插件说明",
        "我的库/首页.md": "# 另起的标题\n先看 [[活着]]，再看[[许三观|那本卖血的]]。\n第二行 ==重点== %%只给自己看%% `[[不是链接]]` ^abc123\n\n![[图 1.png|300]]\n\n![[录音.m4a]]\n\n[[活着#摘录]]\n\n![[许三观]]\n\n还没写的 [[以后再说]]\n\n> [!note]- 折叠的\n> 内容",
        "我的库/附件/图 1.png": png, "我的库/附件/录音.m4a": b"\0\0\0\x18ftypM4A ",
        "我的库/书/活着.md": "---\ntags: [小说, 经典]\n作者: \"[[余华]]\"\n读完: 2026-05-01\n评分: 9\nstatus: 读完\naliases: [To Live]\n---\n# 活着\n摘录 [[许三观]]",
        "我的库/书/许三观.md": "---\ntags:\n  - 小说\n作者: [[余华]]\n评分: 8\nstatus: 想读\n---\n正文",
        "我的库/书/没写属性.md": "只有正文，英文名是 [[to live]]",
        "我的库/人/余华.md": "---\n生年: 1960\n---\n写过 [[书/活着.md|活着]]"})
    r = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("v.zip", z))])
    pages = {p["title"]: p for p in owner.boot()["pages"]}
    root = r["pages"][0]
    assert pages["我的库"]["id"] == root and "插件说明" not in pages and "README" not in pages
    home, yu, books = pages["首页"]["id"], pages["余华"]["id"], next(p for p in owner.boot()["pages"] if p["title"] == "书" and p["parent_id"] == root)
    b = owner.get(f"/databases/{books['id']}")
    col, rows = {p["name"]: p for p in b["props"]}, {x["title"]: x for x in b["rows"]}
    huozhe, xu = rows["活着"], rows["许三观"]
    assert set(rows) == {"活着", "许三观", "没写属性"} and {k: col[k]["type"] for k in ("tags", "作者", "读完", "评分", "status")} == {"tags": "multi_select", "作者": "page_ref", "读完": "date", "评分": "number", "status": "status"}
    assert huozhe["props"][col["作者"]["id"]] == xu["props"][col["作者"]["id"]] == [yu] and huozhe["props"][col["评分"]["id"]] == 9 and len(huozhe["props"][col["tags"]["id"]]) == 2
    d = _doc(home)
    kinds = [n["type"] for n in d]
    assert kinds == ["heading", "paragraph", "image", "audio", "pageLink", "pageLink", "paragraph", "callout"] and d[4]["attrs"]["pageId"] == huozhe["id"] and d[5]["attrs"]["pageId"] == xu["id"]
    line = d[1]["content"]
    assert line[1] == {"type": "mention", "attrs": {**line[1]["attrs"], "kind": "page", "id": huozhe["id"], "label": "活着"}}
    assert next(n for n in line if n.get("text") == "那本卖血的")["marks"][0]["attrs"]["href"] == f"/p/{xu['id']}"
    text = "".join(n.get("text", "") for n in line)
    assert "[[不是链接]]" in text and "只给自己看" not in text and "^abc" not in text and any(m["type"] == "highlight" for n in line if n.get("text") == "重点" for m in n["marks"]) and any(n["type"] == "hardBreak" for n in line)
    assert d[2]["attrs"]["src"].startswith("/api/files/") and "[[以后再说]]" in d[6]["content"][0]["text"]
    assert _doc(rows["没写属性"]["id"])[0]["content"][-1]["attrs"]["id"] == huozhe["id"]  # 别名也认
    assert "生年" in str(_doc(yu)[0]) and any(n.get("type") == "mention" for n in _doc(yu)[1]["content"])
    assert {x["page"]["id"] for x in owner.get(f"/pages/{yu}/backlinks")} >= {huozhe["id"], xu["id"]}


def test_import_notion_relations(owner):
    """Notion 导出的关联列是「标题 (网址)」：导入后仍然是链接，两张表互相指得到。"""
    a, b, x, y = "a" * 32, "b" * 32, "1" * 32, "2" * 32
    z = _zip(**{
        f"项目 {a}.csv": f"Name,任务,备注\n网站改版,\"画图, 上色 (https://www.notion.so/x-{x}?pvs=21), 写稿 (任务%20{b}/写稿%20{y}.md)\",见 画图\n空项目,,\n",
        f"任务 {b}.csv": "Name,项目\n\"画图, 上色\",网站改版 (https://www.notion.so/" + "9" * 32 + ")\n写稿,\n",
        f"任务 {b}/画图 {x}.md": "# 画图, 上色\n\n项目: 网站改版\n\n见 [写稿](https://www.notion.so/" + y + ")",
        f"任务 {b}/写稿 {y}.md": "# 写稿\n\n写着 [[不当成 Obsidian]]"})
    r = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("n.zip", z))])
    dbs = {p["title"]: owner.get(f"/databases/{p['id']}") for p in owner.boot()["pages"] if p["id"] in r["pages"]}
    get = lambda d: ({p["name"]: p for p in dbs[d]["props"]}, {q["title"]: q for q in dbs[d]["rows"]})  # noqa: E731
    (pc, pr), (tc, tr) = get("项目"), get("任务")
    assert pc["任务"]["type"] == tc["项目"]["type"] == "page_ref" and pc["备注"]["type"] == "text"
    assert pr["网站改版"]["props"][pc["任务"]["id"]] == [tr["画图, 上色"]["id"], tr["写稿"]["id"]]
    assert tr["画图, 上色"]["props"][tc["项目"]["id"]] == [pr["网站改版"]["id"]]
    assert _doc(tr["画图, 上色"]["id"])[-1]["content"][-1]["attrs"]["id"] == tr["写稿"]["id"]


def test_table_import_links(owner):
    """往已有的表里导入：链接列按标题认，文字里的 [[标题]] 不分先后都接上，认不出的说出来。"""
    who = owner.database("导入的人")
    li, wang = new_id(), new_id()
    d = owner.database("导入的事", [{"id": "who", "name": "找谁", "type": "relation", "config": {"database_id": who}}, {"id": "ref", "name": "参考", "type": "page_ref"}, {"id": "memo", "name": "备注", "type": "text"}])
    owner.tx({"op": "page.create", "id": li, "db_id": who, "title": "导入的李四"}, {"op": "page.create", "id": wang, "db_id": who, "title": "王五, 小"})
    text = '名称,找谁,参考,备注\n前一件,"导入的李四, 没这个人",,等 [[后一件]] 做完\n后一件,"王五, 小","[[前一件]]",\n'
    res = owner.req("POST", f"/databases/{d}/import", files={"file": ("x.csv", text.encode())}, data={"has_header": "true"})
    assert res == {"rows": 2, "columns": 0, "unlinked": ["没这个人"]}
    b = owner.get(f"/databases/{d}")
    r = {x["title"]: x for x in b["rows"]}
    assert r["前一件"]["props"]["who"] == [li] and r["后一件"]["props"]["who"] == [wang] and r["后一件"]["props"]["ref"] == [r["前一件"]["id"]]
    assert r["前一件"]["props"]["memo"] == f"等 [[{r['后一件']['id']}]] 做完"


def test_half_emoji(owner):
    """被截断的表情只剩一半：换成替代符照常保存，不能让这次修改永远存不上。"""
    p, whole = new_id(), json.dumps("👍 \\ud83d")  # 完整的表情、写着反斜杠的普通文字都不动
    body = '{"workspace_id":"%s","ops":[{"op":"page.create","id":"%s","title":"完成\\ud83d","content":{"type":"doc","content":[{"type":"paragraph","content":[{"type":"text","text":%s},{"type":"text","text":"\\udc4d尾"}]}]}}]}' % (owner.ws, p, whole)
    r = owner.http.post("/api/tx", content=body.encode(), headers={"content-type": "application/json"})
    assert r.status_code == 200 and owner.get(f"/pages/{p}")["page"]["title"] == "完成\ufffd"
    assert "".join(n.get("text", "") for n in ydoc.walk(ydoc.to_json(owner.get(f"/docs/{p}").content))) == "👍 \\ud83d\ufffd尾"


def test_import_keeps_everything(owner):
    """导入：日文编码、带时刻的日期、以日期开头的备注、放不进去的格子、奇怪的文件名。"""
    from app.values import parse_date, parse_number
    owner.req("PATCH", "/me", json={"settings": {"tz_offset": 540}})
    send = lambda name, data, expect=200: owner.req("POST", f"/workspaces/{owner.ws}/import", expect, files=[("upload", (name, data))])  # noqa: E731

    def cell(pid):
        x = owner.get(f"/databases/{pid}")
        return {s["name"]: (s["type"], [r["props"].get(s["id"]) for r in x["rows"]]) for s in x["props"]}
    text = "商品名,買った日,メモ,割引\n牛乳とパン,2026-01-05 10:00,2026-01-05 お店が休み,10%\nノート,2026/1/6 9:30,2026-01-07 返品,5%\n"
    got = cell(send("買い物_all.csv", text.encode("cp932"))["pages"][0])  # 只有 _all 的也是普通文件
    assert got["買った日"] == ("date", [{"start": "2026-01-05T01:00:00.000Z"}, {"start": "2026-01-06T00:30:00.000Z"}])
    assert got["メモ"] == ("text", ["2026-01-05 お店が休み", "2026-01-07 返品"])
    assert got["割引"] == ("number", [0.1, 0.05])
    # 两千行之后才出现的文字也要算进类型里
    late = "名,数\n" + "\n".join(f"r{i},{i}" for i in range(1, 2300)) + "\n末,待定\n"
    assert cell(send("长.csv", late.encode())["pages"][0])["数"][0] == "text"
    # 导进已有的列：认不出来的说出来
    d = owner.database()
    owner.tx({"op": "prop.create", "database_id": d, "id": "amt", "name": "金额", "type": "number", "config": {}}, {"op": "prop.create", "database_id": d, "id": "day", "name": "日子", "type": "date", "config": {}})
    r = owner.req("POST", f"/databases/{d}/import", files={"file": ("x.csv", "名称,金额,日子\n甲,待定,下周\n乙,\"1,200\",2026-01-05\n".encode())}, data={"has_header": "true"})
    assert r["lost"] == {"count": 2, "sample": {"金额": "待定", "日子": "下周"}}
    # 日文 Windows 压的 zip；加了密码的给出说法
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("XXXXXX.md", "本文です".encode("cp932"))
    raw = buf.getvalue().replace(b"XXXXXX", "買い物".encode("cp932"))
    assert owner.get(f"/pages/{send('n.zip', raw)['pages'][0]}")["page"]["title"] == "買い物"
    locked = bytearray(buf.getvalue())
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        locked[locked.index(sig) + off] |= 1
    assert send("locked.zip", bytes(locked), 400)["code"] == "zip_locked"
    assert [parse_date(s, 540) for s in ("2026-01-05T09:00:00+09:00", "2026-01-05 10:00-11:30", "January 5, 2026 1:00 PM", "2026-13-05")] == [
        {"start": "2026-01-05T00:00:00.000Z"}, {"start": "2026-01-05T01:00:00.000Z", "end": "2026-01-05T02:30:00.000Z"}, {"start": "2026-01-05T04:00:00.000Z"}, None]
    assert [parse_number(s) for s in ("1,2", "123 4567", "1,234.5", "50%", "- 5")] == [None, None, 1234.5, 0.5, -5]


def test_convert_and_back(owner, monkeypatch):
    """改成公式再改回来值还在；换关联的表时清掉旧链接，都能撤销；太大的明说不能撤销。"""
    d, a, b = owner.database(), owner.database("甲表"), owner.database("乙表")
    x, y, row = new_id(), new_id(), new_id()
    opts = [{"id": "o1", "name": "急", "color": "red"}, {"id": "o2", "name": "缓", "color": "blue"}]
    owner.tx({"op": "page.create", "id": x, "db_id": a, "title": "x"}, {"op": "page.create", "id": y, "db_id": b, "title": "y"},
             {"op": "prop.create", "database_id": d, "id": "tags", "name": "标签", "type": "multi_select", "config": {"options": opts}},
             {"op": "prop.create", "database_id": d, "id": "day", "name": "日", "type": "date", "config": {}},
             {"op": "prop.create", "database_id": d, "id": "rel", "name": "关", "type": "relation", "config": {"database_id": a}},
             {"op": "page.create", "id": row, "db_id": d, "title": "r", "props": {"tags": ["o1", "o2"], "day": {"start": "2026-01-05"}, "rel": [x]}})
    props = lambda: next(r for r in owner.get(f"/databases/{d}")["rows"] if r["id"] == row)["props"]  # noqa: E731
    conv = lambda i, t, config=None, **kw: owner.tx({"op": "prop.convert", "database_id": d, "id": i, "type": t, "config": config or {}, **kw})["previous"][0]  # noqa: E731
    conv("tags", "formula", {"expression": "1"})
    back = conv("tags", "multi_select")
    names = {o["id"]: o["name"] for s in owner.get(f"/databases/{d}")["props"] if s["id"] == "tags" for o in s["config"]["options"]}
    assert [names[i] for i in props()["tags"]] == ["急", "缓"]
    conv("tags", back["type"], back["config"], values=back["values"])  # 撤销回公式，再改成文字，还是原来的名字
    conv("tags", "text")
    assert props()["tags"] == "急, 缓"
    conv("day", "rollup")
    conv("day", "text")
    assert props()["day"] == "2026-01-05"
    was = conv("rel", "relation", {"database_id": b})
    assert "rel" not in props()
    conv("rel", "relation", was["config"], values=was["values"])
    assert props()["rel"] == [x]
    owner.tx({"op": "prop.update", "database_id": d, "id": "rel", "set": {"config": {"database_id": b}}})
    assert "rel" not in props()
    from app import ops
    owner.tx({"op": "prop.create", "database_id": d, "id": "big", "name": "大", "type": "text", "config": {}},
             *({"op": "page.create", "id": new_id(), "db_id": d, "title": str(i), "props": {"big": "字"}} for i in range(1000)))
    monkeypatch.setattr(ops, "dump_json", lambda v: "x" * 20_000_001)
    assert conv("big", "number") == {"index": 0, "final": True}
    for i in (d, a, b):
        owner.tx({"op": "page.trash", "id": i})
