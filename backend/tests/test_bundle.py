"""Gotion 数据包：导出再导入，换一个工作区也原样。"""
import copy
import io
import json
import random
import re
import zipfile

from app import ydoc
from app.db import read_session
from app.util import new_id


def _js(u, pid):
    return ydoc.to_json(u.get(f"/docs/{pid}").content)


def _nodes(js, kind):
    return [n for n in ydoc.walk(js) if n["type"] == kind]


def _send(u, data, expect=200, **form):
    return u.req("POST", f"/workspaces/{u.ws}/import", expect, files=[("upload", ("x.gotion.zip", data))], data=form)


def _pack(data, assets=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("gotion.json", json.dumps(data, ensure_ascii=False))
        for k, v in assets:
            z.writestr(k, v)
    return buf.getvalue()


def _home(owner, member):
    """一个什么都有一点的页面：两张互相关联的表、仪表盘、链接视图、同步块、附件、自动化。"""
    ids = {k: new_id() for k in "root out projects tasks p1 t1 t2 tpl v_board v_dash widget wv host hv sync".split()}
    owner.tx({"op": "page.create", "id": ids["out"], "title": "包外的页"})
    owner.tx({"op": "page.create", "id": ids["root"], "title": "🔥 手册", "icon": "📘", "settings": {"full_width": True}})
    f = owner.req("POST", "/files", files={"file": ("合同, 终.zip", b"PK-not-a-real-zip")}, data={"workspace_id": owner.ws, "page_id": ids["root"]})
    cover = owner.req("POST", "/files", files={"file": ("封面.png", b"\x89PNG\r\n\x1a\nzz")}, data={"workspace_id": owner.ws, "page_id": ids["root"]})
    title = {"id": "title", "name": "名称", "type": "title"}
    owner.tx({"op": "page.create", "id": ids["projects"], "kind": "database", "title": "项目", "parent_id": ids["root"], "properties": [title]},
             {"op": "page.create", "id": ids["tasks"], "kind": "database", "title": "任务", "parent_id": ids["root"], "cover": cover["url"], "properties": [
                 title, {"id": "st", "name": "状态", "type": "select", "config": {"options": [{"id": "a", "name": "进行中", "color": "blue"}]}},
                 {"id": "who", "name": "负责人", "type": "person"}, {"id": "att", "name": "附件", "type": "files"}, {"id": "note", "name": "备注", "type": "text"},
                 {"id": "due", "name": "截止", "type": "date"}, {"id": "no", "name": "编号", "type": "unique_id", "config": {"prefix": "T"}}, {"id": "n", "name": "数", "type": "number"},
                 {"id": "twice", "name": "两倍", "type": "formula", "config": {"expression": "prop(\"n\") * 2"}}],
              "views": [{"name": "表", "type": "table", "config": {"widths": {"st": 200}}},
                        {"id": ids["v_board"], "name": "看板", "type": "board", "config": {"group_by": "st"}},
                        {"id": ids["v_dash"], "name": "总览", "type": "dashboard", "config": {"widgets": [{"id": ids["widget"], "db": ids["tasks"]}], "globals": [{"db": ids["tasks"], "prop": "st"}]}},
                        {"id": ids["wv"], "host_id": ids["widget"], "name": "图", "type": "chart", "config": {"x": "st"}}]})
    owner.tx({"op": "prop.create", "database_id": ids["tasks"], "id": "proj", "name": "项目", "type": "relation", "config": {"database_id": ids["projects"], "mirror_id": "back"}},
             {"op": "prop.create", "database_id": ids["projects"], "id": "back", "name": "任务", "type": "relation", "config": {"database_id": ids["tasks"], "mirror_id": "proj"}},
             {"op": "prop.create", "database_id": ids["projects"], "id": "cnt", "name": "任务数", "type": "rollup", "config": {"relation": "back", "target": "title", "fn": "count"}})
    owner.tx({"op": "page.create", "id": ids["p1"], "db_id": ids["projects"], "title": "搬家"},
             {"op": "page.create", "id": ids["tpl"], "db_id": ids["tasks"], "title": "周报模板", "is_template": True, "markdown": "模板正文"},
             {"op": "page.create", "id": ids["t2"], "db_id": ids["tasks"], "title": "归档的"}, {"op": "page.archive", "id": ids["t2"]},
             {"op": "page.create", "id": ids["t1"], "db_id": ids["tasks"], "title": "打包", "props": {
                 "st": "a", "who": [owner.id, member.id], "att": [{"name": f["name"], "url": f["url"], "size": f["size"]}], "n": 3, "proj": [ids["p1"]],
                 "note": f"见 [[{ids['p1']}]] 和 [[{ids['out']}]]", "due": {"start": "2099-01-02", "remind": "1d"}}})
    owner.tx({"op": "view.create", "database_id": ids["tasks"], "id": ids["hv"], "host_id": ids["host"], "name": "嵌入", "type": "list", "config": {"filter": {"id": ids["p1"]}}})
    text = lambda s, *m: {"type": "text", "text": s, **({"marks": list(m)} if m else {})}  # noqa: E731
    link = lambda h: {"type": "link", "attrs": {"href": h}}  # noqa: E731
    owner.tx({"op": "page.create", "id": new_id(), "parent_id": ids["root"], "title": "正文页", "content": {"type": "doc", "content": [
        {"type": "paragraph", "attrs": {"id": "blk1"}, "content": [
            text("旧网址", link(f"https://old.example/p/{ids['p1']}#blk1")), text("包外", link(f"/p/{ids['out']}")),
            {"type": "mention", "attrs": {"kind": "page", "id": ids["t1"]}}, {"type": "mention", "attrs": {"kind": "page", "id": ids["out"]}},
            {"type": "mention", "attrs": {"kind": "user", "id": owner.id, "label": "owner"}}]},
        {"type": "pageLink", "attrs": {"pageId": ids["projects"]}}, {"type": "pageLink", "attrs": {"pageId": ids["out"]}},
        {"type": "database", "attrs": {"databaseId": ids["tasks"], "hostId": ids["host"]}},
        {"type": "syncedBlock", "attrs": {"docId": ids["sync"], "pageId": ids["root"]}},
        {"type": "file", "attrs": {"src": f["url"], "name": f["name"]}}]}})
    from app.db import write_session
    with write_session() as db:
        ydoc.set_state(db, ids["sync"], ids["root"], ydoc.from_json({"type": "doc", "content": [{"type": "paragraph", "content": [text("两处一起改")]}]}))
    owner.req("POST", f"/databases/{ids['tasks']}/automations", json={"name": "通知", "trigger": {"type": "prop_changed", "prop_id": "st"}, "actions": [{"type": "notify", "user_ids": [owner.id, member.id]}, {"type": "webhook", "url": "https://hook.example/x"}]})
    owner.tx({"op": "page.update", "id": ids["tasks"], "set": {"settings": {"row_access": {"restrict": True, "rules": [{"by": "who", "role": "content"}]}, "template_id": ids["tpl"]}}})
    return ids


def test_bundle_moves_everything(owner, member, outsider):
    ids = _home(owner, member)
    r = owner.http.get(f"/api/pages/{ids['root']}/export?format=gotion")
    assert r.status_code == 200, r.text
    raw = zipfile.ZipFile(io.BytesIO(r.content)).read("gotion.json").decode()
    assert "secret" not in raw and "包外的页" in raw

    res = _send(outsider, r.content)
    assert len(res["pages"]) == 1 and res["count"] == 8 and res["automations"] == 1 and set(res["people"]) == {"owner", "member"}
    pages = {p["title"]: p for p in outsider.boot()["pages"]}
    root = pages["🔥 手册"]
    assert root["id"] == res["pages"][0] and root["icon"] == "📘" and root["settings"]["full_width"]
    tasks, projects = outsider.get(f"/databases/{pages['任务']['id']}"), outsider.get(f"/databases/{pages['项目']['id']}")
    tid, prid = tasks["page"]["id"], projects["page"]["id"]
    assert tasks["page"]["parent_id"] == projects["page"]["parent_id"] == root["id"]

    # 结构：列、公式、双向关联、视图、仪表盘各归各位
    props = {p["id"]: p for p in tasks["props"]}
    assert props["proj"]["config"] == {"database_id": prid, "mirror_id": "back"} and props["twice"]["config"]["expression"] and props["st"]["config"]["options"][0]["color"] == "blue"
    assert {p["id"]: p for p in projects["props"]}["cnt"]["config"]["relation"] == "back"
    views = {v["name"]: v for v in tasks["views"]}
    assert views["看板"]["config"]["group_by"] == "st" and views["表"]["config"]["widths"] == {"st": 200}
    dash = views["总览"]["config"]
    assert dash["widgets"][0]["db"] == dash["globals"][0]["db"] == tid and dash["widgets"][0]["id"] != ids["widget"]

    # 条目：值、编号、归档、模板、提醒；没有账号的人去掉，包外的链接只留名字
    row = next(x for x in tasks["rows"] if x["title"] == "打包")
    project = next(iter(projects["rows"]))
    v = row["props"]
    assert v["st"] == "a" and v["n"] == 3 and v["proj"] == [project["id"]] and project["props"]["back"] == [row["id"]] and "who" not in v
    assert v["note"] == f"见 [[{project['id']}]] 和 包外的页" and v["due"]["remind"] == "1d" and row["num"] == 3
    assert outsider.http.get(v["att"][0]["url"]).content == b"PK-not-a-real-zip" and outsider.http.get(pages["任务"]["cover"]).status_code == 200
    from sqlalchemy import select
    from app.models import Automation, DbView, Page, Reminder
    with read_session() as db:
        mine = {p.title: p for p in db.scalars(select(Page).where(Page.db_id == tid))}
        assert mine["归档的"].archived_at and mine["周报模板"].is_template and db.get(Page, tid).num == 4 and db.get(Page, tid).settings["template_id"] == mine["周报模板"].id
        assert db.scalar(select(Reminder.id).where(Reminder.page_id == row["id"], Reminder.user_id == outsider.id))
        auto = db.scalars(select(Automation).where(Automation.database_id == tid)).one()
        assert not auto.enabled and auto.actions[0]["user_ids"] == [] and auto.created_by == outsider.id
        assert db.scalar(select(DbView.name).where(DbView.host_id == dash["widgets"][0]["id"])) == "图"
        assert mine["打包"].created_by == outsider.id and mine["打包"].created_at < db.get(Page, tid).created_at + 60_000
        assert db.get(Page, tid).settings["row_access"]["rules"][0]["by"] == "who"

    # 正文
    js = _js(outsider, pages["正文页"]["id"])
    assert "模板正文" in str(_js(outsider, mine["周报模板"].id))
    para = js["content"][0]
    assert para["attrs"]["id"] == "blk1"
    assert para["content"][0]["marks"][0]["attrs"]["href"] == f"/p/{project['id']}#blk1" and "marks" not in para["content"][1]
    assert [n["attrs"]["id"] for n in _nodes(js, "mention")] == [row["id"]] and "包外的页@owner" in "".join(n.get("text", "") for n in ydoc.walk(para))
    assert [n["attrs"]["pageId"] for n in _nodes(js, "pageLink")] == [prid] and js["content"][2]["content"][0]["text"] == "包外的页"
    block = _nodes(js, "database")[0]["attrs"]
    with read_session() as db:
        hv = db.scalars(select(DbView).where(DbView.host_id == block["hostId"])).one()
        assert block["databaseId"] == tid and hv.name == "嵌入" and hv.config["filter"]["id"] == project["id"]
    sync = _nodes(js, "syncedBlock")[0]["attrs"]
    assert sync["pageId"] == root["id"] and sync["docId"] != ids["sync"] and "两处一起改" in str(_js(outsider, sync["docId"]))
    assert outsider.http.get(_nodes(js, "file")[0]["attrs"]["src"]).content == b"PK-not-a-real-zip"

    # 搜索和反向链接都接上了
    hits = lambda q: {x["id"] for x in outsider.get(f"/workspaces/{outsider.ws}/search?q={q}")["results"]}  # noqa: E731
    assert root["id"] in hits("两处一起改") and mine["周报模板"].id not in hits("不存在的词")
    assert outsider.get(f"/pages/{row['id']}")["backlinks"] == 1
    # 旧编号一个不剩
    left = json.dumps([outsider.get(f"/databases/{tid}"), outsider.get(f"/databases/{prid}"), js])
    assert not [k for k, i in ids.items() if i in left]


def test_bundle_same_workspace(owner, member):
    """搬回原来的工作区：得到独立的一份，人员还在，包外的链接照常。"""
    ids = _home(owner, member)
    data = owner.http.get(f"/api/pages/{ids['root']}/export?format=gotion").content
    parent = owner.page("放这里")
    res = _send(owner, data, parent_id=parent)
    assert "people" not in res
    new = {p["title"]: p for p in owner.boot()["pages"] if p.get("parent_id") == res["pages"][0]}
    t = owner.get(f"/databases/{new['任务']['id']}")
    row = next(x for x in t["rows"] if x["title"] == "打包")
    assert row["props"]["who"] == [owner.id, member.id] and f"[[{ids['out']}]]" in row["props"]["note"] and row["id"] != ids["t1"]
    js = _js(owner, new["正文页"]["id"])
    assert ids["out"] in [n["attrs"]["id"] for n in _nodes(js, "mention")] and owner.id in [n["attrs"]["id"] for n in _nodes(js, "mention")]
    owner.tx({"op": "page.update", "id": row["id"], "set": {"title": "改副本"}})
    assert owner.get(f"/pages/{ids['t1']}")["page"]["title"] == "打包"


def test_bundle_partial(owner, member, outsider):
    """只搬一张表：关联的另一张没跟来，那一列变成文字；单独搬一条，各列的值写在正文开头。看不到的列不带。"""
    ids = _home(owner, member)
    one = _send(outsider, owner.http.get(f"/api/pages/{ids['tasks']}/export?format=gotion").content)["pages"][0]
    d = outsider.get(f"/databases/{one}")
    assert next(p for p in d["props"] if p["id"] == "proj")["type"] == "text" and next(r for r in d["rows"] if r["title"] == "打包")["props"]["proj"] == "搬家"
    row = _send(outsider, owner.http.get(f"/api/pages/{ids['t1']}/export?format=gotion").content)["pages"][0]
    first = "".join(n.get("text", "") for n in ydoc.walk(_js(outsider, row)))
    assert "状态: 进行中" in first and "项目: 搬家" in first

    owner.tx({"op": "prop.update", "database_id": ids["tasks"], "id": "n", "set": {"config": {"restrict": "hidden"}}},
             {"op": "page.update", "id": ids["tasks"], "set": {"settings": {"row_access": None}}})
    owner.req("PUT", f"/pages/{ids['root']}/share", json={"principal": f"user:{member.id}", "role": "content"})
    raw = json.loads(zipfile.ZipFile(io.BytesIO(member.http.get(f"/api/pages/{ids['tasks']}/export?format=gotion").content)).read("gotion.json"))
    assert "n" not in {p["id"] for p in raw["props"]} and all("n" not in (p.get("props") or {}) for p in raw["pages"]) and raw["automations"] == []


def test_bundle_workspace_and_errors(owner, outsider):
    r = owner.http.get(f"/api/workspaces/{owner.ws}/export?format=gotion")
    data = json.loads(zipfile.ZipFile(io.BytesIO(r.content)).read("gotion.json"))
    res = _send(outsider, r.content)
    assert res["count"] == len(data["pages"]) and len(res["pages"]) > 1
    assert "bundle_too_new" in outsider.http.post(f"/api/workspaces/{outsider.ws}/import", files=[("upload", ("a.zip", _pack({"format": "gotion", "version": 99})))]).text
    _send(outsider, _pack({"format": "gotion", "version": 1}), 400)
    _send(outsider, _pack({"format": "gotion", "version": 1, "pages": [], "props": [], "views": []}), 400)
    a, b, c = new_id(), new_id(), new_id()  # 互为上级的两页够不着，丢掉；不会死循环
    loop = {"format": "gotion", "version": 1, "props": [], "views": [], "pages": [{"id": a, "parent_id": b, "title": "甲"}, {"id": b, "parent_id": a, "title": "乙"}, {"id": c, "title": "丙"}]}
    assert _send(outsider, _pack(loop))["count"] == 1
    # 别人工作区里的编号不能借数据包指过去
    p = owner.page("不给看的标题")
    spy = {"format": "gotion", "version": 1, "props": [], "views": [], "pages": [{"id": c, "title": "探"}], "docs": {c: {"page": c, "content": [{"type": "pageLink", "attrs": {"pageId": p}}]}}}
    assert p not in str(_js(outsider, _send(outsider, _pack(spy))["pages"][0]))


def test_bundle_broken(owner, member, outsider):
    """随手改坏的数据包只会报错或跳过，不会把服务弄出 500，也不会留下半截。"""
    ids = _home(owner, member)
    good = json.loads(zipfile.ZipFile(io.BytesIO(owner.http.get(f"/api/pages/{ids['root']}/export?format=gotion").content)).read("gotion.json"))
    rnd, seen = random.Random(7), {}
    junk = [None, 0, -1, "", "x" * 600, [], {}, [None], {"a": None}, True, 1e300, "\x00", new_id(), "\ud83d"]

    def spots(x, path=()):
        yield path
        for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            yield from spots(v, (*path, k))
    where = [p for p in spots(good) if p]
    for _ in range(400):
        bad = copy.deepcopy(good)
        for path in rnd.sample(where, rnd.choice((1, 1, 3))):
            at = bad
            try:
                for k in path[:-1]:
                    at = at[k]
                at[path[-1]] = rnd.choice(junk)
            except (KeyError, IndexError, TypeError):
                pass
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("gotion.json", json.dumps(bad))
        before = len(outsider.boot()["pages"]) if rnd.random() < 0.1 else None
        r = outsider.http.post(f"/api/workspaces/{outsider.ws}/import", files=[("upload", ("a.zip", buf.getvalue()))])
        assert r.status_code in (200, 400), (path, r.status_code, r.text[:300])
        seen[r.status_code] = seen.get(r.status_code, 0) + 1
        if r.status_code == 400 and before is not None:
            assert len(outsider.boot()["pages"]) == before
    assert seen[200] > 100, seen


def test_markdown_export_keeps_files(owner):
    """Markdown 导出：「文件」列的附件也在包里；导回来仍是附件，图标、同名条目的正文各归各位。"""
    root = owner.page("资料", icon="🗂️")
    f = owner.req("POST", "/files", files={"file": ("合同, 终.zip", b"zipzip")}, data={"workspace_id": owner.ws, "page_id": root})
    d = owner.database("清单", [{"id": "f", "name": "附件", "type": "files"}], parent_id=root)
    for n in range(11):
        owner.tx({"op": "page.create", "id": new_id(), "db_id": d, "title": "同名", "icon": "🍎", "markdown": f"第{n}篇",
                  "props": {"f": [{"name": f["name"], "url": f["url"]}, {"name": "网上", "url": "https://example.com/a.pdf"}]} if n == 3 else {}})
    data = owner.http.get(f"/api/pages/{root}/export?format=md&subpages=true").content
    z = zipfile.ZipFile(io.BytesIO(data))
    path = next(n for n in z.namelist() if n.startswith("assets/"))
    assert z.read(path) == b"zipzip" and path in z.read("资料/清单.csv").decode("utf-8-sig")
    new = owner.req("POST", f"/workspaces/{owner.ws}/import", files=[("upload", ("a.zip", data))])["pages"]
    assert len(new) == 1 and (p := owner.get(f"/pages/{new[0]}")["page"])["title"] == "资料" and p["icon"] == "🗂️"
    kid = next(x for x in owner.boot()["pages"] if x.get("parent_id") == new[0])
    t = owner.get(f"/databases/{kid['id']}")
    got = sorted(t["rows"], key=lambda r: r["position"])
    assert [re.sub(r"\D", "", owner.get(f"/pages/{r['id']}/markdown")["markdown"].split("第")[1]) for r in got] == [str(i) for i in range(11)] and {r["icon"] for r in got} == {"🍎"}
    col = next(x["id"] for x in t["props"] if x["type"] == "files")
    files = got[3]["props"][col]
    assert owner.http.get(files[0]["url"]).content == b"zipzip" and files[1]["url"] == "https://example.com/a.pdf" and not got[2].get("props")


def test_collection_follows_copy(owner, outsider):
    """复制、搬走一张合集：一起带走的表换成副本自己的，没带走的不留空指向。"""
    root = owner.page("合集的家")
    a, b = (owner.database(t, [{"id": "n", "name": "数", "type": "number"}], parent_id=root) for t in ("合集表一", "合集表二"))
    far = owner.database("别处的表")
    owner.tx({"op": "page.create", "id": (x := new_id()), "db_id": b, "title": "原件"},
             {"op": "page.update", "id": a, "set": {"settings": {"sources": [{"db": b, "map": {"n": "n"}}, {"db": far}], "new_in": b, f"at:{x}": "Vk"}}})
    of = lambda u, r: {p["title"]: p for p in u.boot()["pages"] if p.get("parent_id") == r}  # noqa: E731
    nid = new_id()
    owner.tx({"op": "page.duplicate", "id": root, "new_id": nid})
    kids = of(owner, nid)
    s = kids["合集表一"]["settings"]
    assert s["sources"] == [{"db": kids["合集表二"]["id"], "map": {"n": "n"}}, {"db": far}] and s["new_in"] == kids["合集表二"]["id"] != b
    assert {k: v for k, v in s.items() if k.startswith("at:")} == {f"at:{owner.get('/databases/' + kids['合集表二']['id'])['rows'][0]['id']}": "Vk"}
    kids = of(outsider, _send(outsider, owner.http.get(f"/api/pages/{root}/export?format=gotion").content)["pages"][0])
    s = kids["合集表一"]["settings"]
    assert s["sources"] == [{"db": kids["合集表二"]["id"], "map": {"n": "n"}}] and s["new_in"] == kids["合集表二"]["id"]
    alone = _send(outsider, owner.http.get(f"/api/pages/{a}/export?format=gotion").content)["pages"][0]
    s = next(p for p in outsider.boot()["pages"] if p["id"] == alone)["settings"]
    assert s["sources"] == [] and "new_in" not in s and not [k for k in s if k.startswith("at:")]
