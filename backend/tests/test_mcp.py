"""AI 助手接入（MCP）：两代协议、工具、权限。"""
import json

import pytest

from app import ydoc
from app.util import new_id
from tests.conftest import TestClient, app

M = "io.modelcontextprotocol/"


class Mcp:
    def __init__(self, user, readonly=False):
        self.token = user.req("POST", f"/workspaces/{user.ws}/tokens", json={"name": "ai", "readonly": readonly})["token"]
        self.http = TestClient(app, headers={"Authorization": f"Bearer {self.token}"})

    def raw(self, method, params=None, **headers):
        p = {**(params or {}), "_meta": {M + "protocolVersion": "2026-07-28", M + "clientCapabilities": {}}}
        h = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method, **({"Mcp-Name": p["name"]} if "name" in p else {}), **headers}
        return self.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": p}, headers=h)

    def __call__(self, name, bad=False, **args):
        r = self.raw("tools/call", {"name": name, "arguments": args}).json()["result"]
        assert r["resultType"] == "complete" and r["isError"] == bad, r
        texts = [c["text"] for c in r["content"]]
        return texts[0] if bad else (json.loads(texts[0]), *texts[1:]) if len(texts) > 1 else json.loads(texts[0])


@pytest.fixture(scope="module")
def ai(owner):
    return Mcp(owner)


def test_protocol(ai, owner):
    c = ai.http
    d = ai.raw("server/discover").json()["result"]
    assert "2026-07-28" in d["supportedVersions"] and d["capabilities"] == {"tools": {}} and d["ttlMs"] and d["cacheScope"] == "private"
    tools = ai.raw("tools/list").json()["result"]["tools"]
    assert {"search", "create_pages"} <= {t["name"] for t in tools} and all(t["inputSchema"]["type"] == "object" for t in tools)
    # 旧版：先握手，再发通知
    old = lambda method, **p: c.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": method, "params": p})
    assert old("initialize", protocolVersion="2025-06-18", capabilities={}).json()["result"]["protocolVersion"] == "2025-06-18"
    assert old("initialize", protocolVersion="1999-01-01").json()["result"]["protocolVersion"] == "2025-11-25"
    r = c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202 and not r.content
    assert old("ping").json()["result"] == {} and "resultType" not in old("tools/list").json()["result"]
    # 出错
    assert (r := ai.raw("nope")).status_code == 404 and r.json()["error"]["code"] == -32601
    assert (r := ai.raw("tools/list", **{"Mcp-Method": "x"})).status_code == 400 and r.json()["error"]["code"] == -32020
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": {M + "protocolVersion": "2030-01-01", M + "clientCapabilities": {}}}}, headers={"MCP-Protocol-Version": "2030-01-01", "Mcp-Method": "tools/list"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32022 and "2026-07-28" in r.json()["error"]["data"]["supported"]
    assert ai.raw("tools/call", {"name": "nope"}).json()["error"]["code"] == -32602
    assert c.post("/mcp", content=b"{").json()["error"]["code"] == -32700
    assert c.get("/mcp").status_code == 405 and c.delete("/mcp").status_code == 405
    assert ai.raw("tools/list", Origin="https://evil.example").status_code == 403
    r = TestClient(app).post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Bearer")
    assert owner.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401  # 只认令牌，不认网页登录


def test_tables(ai, owner):
    db = ai("create_database", title="AI 书单", title_column="书名", columns=[
        {"name": "状态", "type": "status", "options": ["想读", "在读", "读完"]}, {"name": "标签", "type": "multi_select"}, {"name": "价格", "type": "number"},
        {"name": "读完日期", "type": "date"}, {"name": "备注", "type": "text"}, {"name": "相关", "type": "page_ref"}, {"name": "推荐人", "type": "person"}])
    did = db["id"]
    assert [c["name"] for c in db["columns"]][:2] == ["书名", "状态"] and set(db["columns"][1]["options"]) == {"想读", "在读", "读完"}
    made = ai("create_pages", database=did, pages=[
        {"title": "呐喊", "properties": {"状态": "读完", "标签": ["小说", "经典"], "价格": 30, "读完日期": "2026-05-01", "推荐人": "owner"}, "markdown": "## 摘录\n\n救救孩子"},
        {"title": "彷徨", "properties": {"状态": "在读", "标签": ["小说"], "价格": "¥45", "备注": "接着 [[呐喊]] 读", "相关": ["呐喊"]}},
        {"title": "围城", "properties": {"状态": "想读", "价格": 50}}])["created"]
    nahan, panghuang, weicheng = (m["id"] for m in made)
    r = ai("query_database", id=did, where=[{"column": "标签", "op": "equals", "value": "小说"}], sort="-价格")
    assert [x["title"] for x in r["rows"]] == ["彷徨", "呐喊"] and r["total"] == 2
    row = r["rows"][0]
    assert row["价格"] == 45 and row["相关"] == [{"id": nahan, "title": "呐喊"}] and row["备注"] == f"接着 [[{nahan}|呐喊]] 读"
    q = lambda **w: [x["title"] for x in ai("query_database", id=did, where=[w])["rows"]]
    assert q(column="价格", op="gte", value=45) == ["彷徨", "围城"] and q(column="读完日期", op="is_not_empty") == ["呐喊"]
    assert q(column="读完日期", op="lt", value="2026-06-01") == ["呐喊"] and q(column="状态", op="not_equals", value="读完") == ["彷徨", "围城"]
    assert q(column="相关", op="equals", value="呐喊") == ["彷徨"] and q(column="推荐人", op="contains", value="own") == ["呐喊"] and q(column="书名", op="contains", value="城") == ["围城"]
    s = ai("summarize_database", id=did, group_by="标签", numbers=["价格"])["groups"]
    assert s[0] == {"group": "小说", "count": 2, "价格": {"sum": 75, "average": 37.5, "min": 30, "max": 45, "filled": 2}} and {"group": "(empty)", "count": 1, "价格": {"sum": 50, "average": 50, "min": 50, "max": 50, "filled": 1}} in s
    assert ai("summarize_database", id=did, group_by="读完日期", by="month")["groups"][0]["group"] in ("2026-05", "(empty)")
    # 读出来的值原样写回去，一点不变
    before = owner.get(f"/databases/{did}")["rows"]
    ai("update_page", id=panghuang, properties={k: v for k, v in row.items() if k not in ("id", "title")})
    assert {r["id"]: r["props"] for r in owner.get(f"/databases/{did}")["rows"]} == {r["id"]: r["props"] for r in before}
    # 改和清空
    out = ai("update_page", id=f"http://x/p/{weicheng}", title="围城（钱锺书）", properties={"价格": None, "状态": "读完", "标签": ["新标签"]})
    assert out["title"] == "围城（钱锺书）" and "价格" not in out["properties"] and out["properties"]["标签"] == ["新标签"]
    # 写错了能看懂错在哪
    assert "columns are" in ai("update_page", bad=True, id=weicheng, properties={"没有这列": 1})
    assert "not a number" in ai("update_page", bad=True, id=weicheng, properties={"价格": "很贵"})
    assert "nothing titled" in ai("update_page", bad=True, id=weicheng, properties={"相关": ["不存在的书"]})
    assert "no such member" in ai("update_page", bad=True, id=weicheng, properties={"推荐人": "谁"})
    assert "not a date" in ai("update_page", bad=True, id=weicheng, properties={"读完日期": "某天"})
    assert "Invalid arguments" in ai("query_database", bad=True, id=did, limit=9999)
    # 一条错了整批都不写
    n = len(owner.get(f"/databases/{did}")["rows"])
    ai("create_pages", bad=True, database=did, pages=[{"title": "好的"}, {"title": "坏的", "properties": {"价格": "x"}}])
    assert len(owner.get(f"/databases/{did}")["rows"]) == n
    assert "评分" in [c["name"] for c in ai("add_columns", database=did, columns=[{"name": "评分", "type": "number"}])["columns"]]
    # 标题列又列了一遍、或没说哪列是标题：并成一列，不多出一列空的
    for kw in ({"title_column": "名称"}, {}):
        r = ai("create_database", title="器材", columns=[{"name": "名称", "type": "text"}, {"name": "数量", "type": "number"}], **kw)
        assert [(c["name"], c["type"]) for c in r["columns"]] == [("名称", "title"), ("数量", "number")]
    assert ai("create_database", title="数", columns=[{"name": "数量", "type": "number"}])["columns"][0] == {"name": "名称", "type": "title"}  # 跟着界面语言
    assert "unique" in ai("create_database", bad=True, title="重", columns=[{"name": "甲", "type": "text"}, {"name": "乙", "type": "number"}, {"name": "乙", "type": "date"}])
    assert "already exist" in ai("add_columns", bad=True, database=did, columns=[{"name": "评分", "type": "text"}])
    assert "database or parent" in ai("create_pages", bad=True, database=did, parent=nahan, pages=[{"title": "x"}])


def test_pages_and_links(ai, owner):
    a = ai("create_pages", pages=[{"title": "AI 笔记甲", "icon": "📝", "markdown": "开头\n\n```\n[[AI 笔记甲]]\n```"}])["created"][0]["id"]
    b = ai("create_pages", parent=a, pages=[{"title": "AI 笔记乙", "markdown": f"见 [[AI 笔记甲]] 和 [别的说法](/p/{a})，还有 [[没有这页]]"}])["created"][0]["id"]
    meta, body = ai("get_page", id=b)
    assert meta["parent"]["title"] == "AI 笔记甲" and "[[没有这页]]".replace("[", "\\[").replace("]", "\\]") in body and f"/p/{a}" in body
    owner.tx({"op": "page.update", "id": a, "set": {"title": "改名后的甲"}})
    assert "改名后的甲" in ai("get_page", id=b)[1]  # [[…]] 变成了真链接，对方改名跟着变
    links = ai("get_links", id=a)
    assert {"from": "AI 笔记乙", "from_id": b, "to": "改名后的甲", "to_id": a} in links["links"]
    assert ai("search", query="别的说法")["results"][0]["id"] == b
    assert next(p for p in ai("browse")["pages"] if p["id"] == a)["children"] == 1 and [p["id"] for p in ai("browse", parent=a)["pages"]] == [b]
    ai("write_content", id=a, markdown="接在后面")
    assert ai("get_page", id=a)[1].startswith("开头") and "接在后面" in ai("get_page", id=a)[1]
    n = len(owner.get(f"/pages/{a}/versions"))
    ai("write_content", id=a, markdown="全新内容", mode="replace")
    assert ai("get_page", id=a)[1].strip() == "全新内容"
    vs, old_text = owner.get(f"/pages/{a}/versions"), lambda v: json.dumps(ydoc.to_json(owner.get(f"/pages/{a}/versions/{v}").content), ensure_ascii=False)
    assert len(vs) > n and "接在后面" in old_text(vs[1]["id"])  # 换掉之前的内容还找得回来
    ai("write_content", id=a, markdown="长" * 70_000, mode="replace")
    meta, body = ai("get_page", id=a)
    assert meta["next_offset"] == 60_000 and len(body) == 60_000 and len(ai("get_page", id=a, offset=60_000)[1].strip()) == 10_000
    ai("update_page", id=b, trashed=True)
    assert "not_found" in ai("get_page", bad=True, id=b)
    ai("update_page", id=b, trashed=False)
    ai("get_page", id=b)


def test_permissions(ai, owner, member):
    secret, d = owner.page("AI 私密页"), owner.database("AI 限制表", [{"id": "h", "name": "底价", "type": "number", "config": {"restrict": "hidden"}}, {"id": "l", "name": "定价", "type": "number", "config": {"restrict": "locked"}}, {"id": "r", "name": "链接", "type": "page_ref"}])
    rid = new_id()
    owner.tx({"op": "page.create", "id": rid, "db_id": d, "title": "一条", "props": {"h": 5, "l": 9, "r": [secret]}})
    owner.req("PUT", f"/pages/{d}/share", json={"principal": f"user:{member.id}", "role": "content"})
    m = Mcp(member)
    assert "not_found" in m("get_page", bad=True, id=secret) and not m("search", query="AI 私密页")["results"]
    assert [c["name"] for c in m("get_database", id=d)["columns"]] == ["名称", "定价", "链接"]
    row = m("query_database", id=d)["rows"][0]
    assert "底价" not in row and row["链接"] == [{"id": secret, "title": None}]
    assert "底价" in m("query_database", bad=True, id=d, where=[{"column": "底价", "op": "gt", "value": 1}])
    assert "locked" in m("update_page", bad=True, id=rid, properties={"定价": 1})
    assert "forbidden" in m("add_columns", bad=True, database=d, columns=[{"name": "x", "type": "text"}])
    m("update_page", id=rid, properties={"链接": row["链接"]})  # 看不到的链接原样写回，不会丢
    assert m("query_database", id=d)["rows"][0]["链接"] == row["链接"]
    ro = Mcp(owner, readonly=True)
    assert "create_pages" not in {t["name"] for t in ro.raw("tools/list").json()["result"]["tools"]} and "read-only" in ro("create_pages", bad=True, pages=[{"title": "x"}])
    assert ro("get_database", id=d)["columns"][1]["name"] == "底价"


def test_links_in_any_order(ai):
    """同一批里先写的可以链接后写的（正文、文字格子、关联列都行）；没对上的要说出来，不能默默变成文字。"""
    did = ai("create_database", title="人物", columns=[{"name": "姓名", "type": "text"}, {"name": "备注", "type": "text"}, {"name": "师父", "type": "page_ref"}])["id"]
    r = ai("create_pages", database=did, pages=[
        {"title": "", "properties": {"姓名": "学徒阿一", "备注": "跟着 [[老周师傅]]", "师父": ["老周师傅"]}, "markdown": "今天 [[老周师傅]] 教了我，还提到 [[查无此人]]"},
        {"title": "老周师傅", "markdown": "带过 [[学徒阿一]]"}])
    (yi, zhou), names = (m["id"] for m in r["created"]), [m["title"] for m in r["created"]]
    assert names == ["学徒阿一", "老周师傅"] and r["unlinked"] == ["查无此人"]
    links = ai("get_links", id=zhou)["links"]
    assert {(x["from_id"], x["to_id"]) for x in links} >= {(yi, zhou), (zhou, yi)}
    row = next(x for x in ai("query_database", id=did)["rows"] if x["id"] == yi)
    assert row["师父"] == [{"id": zhou, "title": "老周师傅"}] and row["备注"] == f"跟着 [[{zhou}|老周师傅]]"
    assert ai("write_content", id=yi, markdown="再见 [[也没有]]")["unlinked"] == ["也没有"] and "unlinked" not in ai("write_content", id=yi, markdown="再见 [[老周师傅]]")
    assert ai("update_page", id=yi, properties={"备注": "[[写错了]]"})["unlinked"] == ["写错了"]
    assert "not a database row" in ai("update_page", bad=True, id=ai("create_pages", pages=[{"title": "散页"}])["created"][0]["id"], properties={"x": 1})


def test_collection(owner, member):
    """合集：设置里写了合并哪些表，脚本接口和 AI 助手读到的和界面上一样。"""
    opt = lambda *names, k="": [{"id": f"{k}{i}", "name": n, "color": "gray"} for i, n in enumerate(names)]  # noqa: E731
    row = lambda d, title, **props: owner.page(title, db_id=d, props=props)  # noqa: E731
    a = owner.database("合集甲", [{"id": "s", "name": "进度", "type": "select", "config": {"options": opt("要做", "做完")}}, {"id": "n", "name": "花费", "type": "number"},
                                {"id": "u", "name": "编号", "type": "unique_id", "config": {"prefix": "A"}}, {"id": "m", "name": "说明", "type": "text"}])
    b = owner.database("合集乙", [{"id": "s2", "name": " 进度 ", "type": "select", "config": {"options": opt("做完", "搁置", k="b")}}, {"id": "cost", "name": "价钱", "type": "number"},
                                {"id": "u2", "name": "号", "type": "unique_id", "config": {"prefix": "B"}}, {"id": "x", "name": "说明", "type": "number"}])
    other = owner.database("合集丙", [{"id": "s", "name": "别的", "type": "text"}, {"id": "n", "name": "花费", "type": "number"}])
    secret = owner.database("合集丁", [{"id": "n", "name": "花费", "type": "number"}])
    owner.req("PUT", f"/pages/{secret}/inherit", json={"inherit": False})
    row(a, "甲一", s="0", n=1, m="话"), row(a, "甲二", s="1", n=2)
    b1 = row(b, "乙一", s2="b0", cost=10, x=5)
    row(b, "乙二", s2="b1", cost=20), row(other, "丙一", s="字", n=100), row(secret, "丁一", n=1000)
    owner.tx({"op": "page.create", "id": new_id(), "db_id": b, "title": "乙模板", "is_template": True})
    link = lambda *sources: owner.tx({"op": "page.update", "id": a, "set": {"settings": {"sources": list(sources)}}})  # noqa: E731
    link({"db": b, "map": {"n": "cost"}}, {"db": other}, {"db": secret}, {"db": new_id()}, {"db": a})

    ai = Mcp(owner, True)
    d = ai("get_database", id=a)
    cols = {c["name"]: c for c in d["columns"]}
    assert d["rows"] == 6 and [x["title"] for x in d["combines"]] == ["合集乙", "合集丙", "合集丁"] and cols["进度"]["options"] == ["要做", "做完", "搁置"]
    rows = {r["title"]: r for r in ai("query_database", id=a)["rows"]}
    assert set(rows) == {"甲一", "甲二", "乙一", "乙二", "丙一", "丁一"} and "_database" not in rows["甲一"]
    assert rows["乙一"] == {"id": b1, "title": "乙一", "_database": "合集乙", "进度": "做完", "花费": 10, "编号": "B-1"}  # 同名不同类型的「说明」不对应
    assert rows["丙一"] == {"id": rows["丙一"]["id"], "title": "丙一", "_database": "合集丙", "花费": 100}  # 编号只在有编号列的表里有
    r = ai("query_database", id=a, where=[{"column": "进度", "op": "equals", "value": "做完"}], sort="-花费")
    assert [x["title"] for x in r["rows"]] == ["乙一", "甲二"]
    assert {g["group"]: (g["count"], g["花费"]["sum"]) for g in ai("summarize_database", id=a, group_by="进度", numbers=["花费"])["groups"]} == {"要做": (1, 1), "做完": (2, 12), "搁置": (1, 20), "(empty)": (2, 1100)}

    # 脚本接口：一条一条翻也不漏不重
    ask = lambda h, **kw: h.post(f"/api/v1/databases/{a}/query", json=kw).json()  # noqa: E731
    seen, after = [], None
    while True:
        r = ask(ai.http, limit=1, **({"after": after} if after else {}))
        seen += [(x["properties"]["名称"], x["database_id"]) for x in r["results"]]
        if not (after := r["after"]):
            break
    assert [t for t, _ in seen] == ["甲一", "甲二", "乙一", "乙二", "丙一", "丁一"] and dict(seen)["乙一"] == b
    assert [x["id"] for x in ask(ai.http, filter={"进度": "做完", "花费": 10})["results"]] == [b1]
    d = ai.http.get(f"/api/v1/databases/{a}").json()
    assert [o["name"] for s in d["properties"] if s["name"] == "进度" for o in s["config"]["options"]] == ["要做", "做完", "搁置"] and len(d["combines"]) == 3

    # 日历订阅也带上合并进来的：按对应的日期列
    for i, k in ((a, "d1"), (b, "d2")):
        owner.tx({"op": "prop.create", "database_id": i, "id": k, "name": "哪天", "type": "date", "config": {}})
    owner.tx({"op": "page.props", "id": b1, "set": {"d2": {"start": "2071-07-07"}}})
    token = owner.req("POST", f"/databases/{a}/calendar/d1")["token"]
    assert "SUMMARY:乙一" in ai.http.get(f"/api/calendar/{token}.ics").text

    # 看不到的表和隐藏的列，合并后也看不到
    owner.tx({"op": "prop.update", "database_id": b, "id": "cost", "set": {"config": {"restrict": "hidden"}}})
    owner.req("PUT", f"/pages/{a}/share", json={"principal": "workspace", "role": "view"})
    owner.req("PUT", f"/pages/{b}/share", json={"principal": "workspace", "role": "view"})
    for i in (a, b):
        owner.req("PUT", f"/pages/{i}/inherit", json={"inherit": False})
    guest = Mcp(member, True)
    rows = {r["title"]: r for r in guest("query_database", id=a)["rows"]}
    assert "丁一" not in rows and "花费" not in rows["乙一"] and rows["甲二"]["花费"] == 2
    assert "合集丁" not in str(guest("get_database", id=a)) and "丁一" not in str(ask(guest.http)) and 10 not in [x["properties"]["花费"] for x in ask(guest.http)["results"]]

    # 设置里写坏了也照常打开
    link({"db": b, "map": [1]}, {"db": 5}, "x", {"db": other, "map": {"n": ["y"]}})
    assert ai("query_database", id=a)["total"] == 5
    owner.tx({"op": "page.trash", "id": b})
    assert ai("query_database", id=a)["total"] == 3
