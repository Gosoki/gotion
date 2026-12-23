"""给 AI 助手用的工具（MCP）：找、读、写页面和数据表。权限和令牌的主人一致。

说明文字是写给模型看的，用英文；输入输出一律用名字而不是内部编号，链接写成 [[编号]] 或 [[标题]]。
"""
import json
import re
from collections import Counter
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from . import derive, fts, graph, markdown_in, render, serialize, ydoc
from .db import read_session, write_session
from .errors import ApiError, bad, not_found
from .models import ApiToken, DbProperty, Member, Page, PageText, User
from .ops import Tx
from .perms import CONTENT, EDIT, VIEW, Access, chunks
from .routers.databases import _rows
from .routers.public_api import _props_in, _schema, write_body
from .tabular import status_options
from .util import snippet
from .values import LINK, OptionPool, clean, parse_date, parse_number, to_plain

INSTRUCTIONS = """Gotion is a Notion-like workspace: pages (rich text) and databases (tables whose rows are pages).
Start with `search` or `browse` to get ids; call `get_database` before writing rows so column names and options are right.
Links are first-class. Anywhere text goes (page Markdown or a text cell) write [[id]] or [[Exact title]] to link another page or row; backlinks appear automatically. Names returned in `unlinked` matched no page and stayed plain text: fix the title or create that page.
Property values use column names and option names. Dates are ISO strings ("2026-05-01", "2026-05-01T09:00:00Z") or {"start","end"}. Set a value to null to clear it.
Formula and rollup columns are computed in the app and are not returned here."""
BODY = 60_000  # 一次最多给多少字的正文，再长要分段取
TYPES = ("text", "number", "select", "multi_select", "status", "date", "person", "checkbox", "url", "email", "phone", "files", "place", "page_ref", "backlinks", "relation", "unique_id", "created_time", "created_by", "updated_time", "updated_by")
COMPUTED = {"formula", "rollup", "button"}
WORDS = {"zh": ("名称", "表格", ["未开始", "进行中", "已完成"]), "ja": ("名前", "テーブル", ["未着手", "進行中", "完了"]), "en": ("Name", "Table", ["Not started", "In progress", "Done"])}
WIKI = re.compile(r"\[\[([^\[\]|\n]{1,300})(?:\|[^\[\]\n]*)?\]\]")
ID = re.compile(r"[0-9a-f]{32}")


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


PageId = Field(description="Page, row or database id (32 hex characters) or its URL")


class Ctx:
    """一次调用：数据库会话、权限、名字对照。"""

    def __init__(self, db, t: ApiToken):
        self.db, self.t, self.a = db, t, Access(db, t.user_id)
        self._titles: dict[str, str | None] = {}
        self.unlinked: dict[str, None] = {}  # 没对上的 [[…]]，按出现的先后
        self._users: dict[str, tuple[str, str]] | None = None

    @property
    def words(self) -> tuple:
        """没说名字时用的默认叫法：标题列、第一个视图、状态选项，跟着令牌主人的界面语言。"""
        return WORDS.get((self.db.get(User, self.t.user_id).settings or {}).get("locale"), WORDS["en"])

    @property
    def users(self) -> dict[str, tuple[str, str]]:
        if self._users is None:
            self._users = {i: (n, e) for i, n, e in self.db.execute(select(User.id, User.name, User.email).join(Member, Member.user_id == User.id).where(Member.workspace_id == self.t.workspace_id))}
        return self._users

    def titles(self, ids) -> dict[str, str | None]:
        """看不到的页面标题是 None。"""
        for part in chunks({i for i in ids if i not in self._titles}):
            self.a.preload(part)
            found = {i: n for i, n in self.db.execute(select(Page.id, Page.title).where(Page.id.in_(part), Page.workspace_id == self.t.workspace_id)) if self.a.role(i) >= VIEW and not self.a.trashed(i)}
            self._titles.update({i: found.get(i) for i in part})
        return self._titles

    def page(self, ref: str, need: int = VIEW) -> Page:
        m = ID.search(ref)
        p = self.db.get(Page, m[0]) if m else None
        if p is None or p.workspace_id != self.t.workspace_id or self.a.role(p.id) < VIEW or self.a.trashed(p.id):
            raise not_found(f"no page with id {ref!r}; use search to find it")
        self.a.require(p.id, need)
        return p

    def database(self, ref: str, need: int = VIEW) -> Page:
        p = self.page(ref, need)
        if p.kind != "database":
            raise bad("not_a_database", f"{p.id} is a page" + (f"; its database is {p.db_id}" if p.db_id else ""))
        return p

    def find(self, title: str, did: str | None = None) -> str | None:
        """按标题找页面；重名时认最近改过的。did 限定在某张表里。"""
        q = select(Page.id).where(Page.workspace_id == self.t.workspace_id, func.lower(Page.title) == title.strip().lower(), Page.trashed_at.is_(None), Page.is_template.is_(False)).order_by(Page.updated_at.desc()).limit(50)
        ids = list(self.db.scalars(q.where(Page.db_id == did) if did else q))
        self.a.preload(ids)
        return next((i for i in ids if self.a.role(i) >= VIEW and not self.a.trashed(i)), None)

    # ── 输出 ──
    def value(self, r: dict, s: DbProperty):
        v = (r.get("props") or {}).get(s.id)
        if s.type in ("created_time", "updated_time"):
            return iso(r["created_at" if s.type == "created_time" else "updated_at"])
        if s.type in ("created_by", "updated_by"):
            return self.users.get(r[s.type], ("",))[0] or None
        if s.type == "unique_id":
            prefix = (s.config or {}).get("prefix")
            return f"{prefix}-{r['num']}" if prefix and r.get("num") else r.get("num")
        if v is None:
            return None
        if s.type == "multi_select":
            names = {o["id"]: o.get("name", "") for o in (s.config or {}).get("options", [])}
            return [names[i] for i in v if i in names]
        if s.type == "person":
            return [self.users[i][0] for i in v if i in self.users]
        if s.type in ("relation", "page_ref"):
            names = self.titles(v)
            return [{"id": i, "title": names[i]} for i in v]
        if s.type == "text":
            names = self.titles(LINK.findall(v)) if "[[" in v else {}
            return LINK.sub(lambda m: f"[[{m[1]}|{names.get(m[1]) or ''}]]", v)
        if s.type == "date":
            return v if v.get("end") or v.get("remind") else v["start"]
        if s.type in ("number", "checkbox", "files", "url", "email", "phone", "place"):
            return v
        return to_plain(s.type, v, s.config or {}, {}, {}) or None

    def props(self, r: dict, schema: list[DbProperty]) -> dict:
        out = {s.name: self.value(r, s) for s in schema if s.type not in COMPUTED | {"title", "backlinks"}}
        return {k: v for k, v in out.items() if v not in (None, [], "")}

    def body(self, pid: str) -> str:
        js = ydoc.original(ydoc.to_json(ydoc.load_state(self.db, pid)))
        names = {i: n for i, n in self.titles(render.extract_refs(js).pages).items() if n is not None}

        def synced(doc_id: str):
            from .models import Doc
            d = self.db.get(Doc, doc_id)
            return ydoc.original(ydoc.to_json(ydoc.load_state(self.db, doc_id))) if d and self.a.role(d.page_id) >= VIEW else None
        return render.to_markdown(js, render.Ctx(names, {i: u[0] for i, u in self.users.items()}, synced=synced))

    # ── 输入 ──
    def link(self, ref: str) -> str | None:
        m = ID.fullmatch(ref.strip())
        hit = (m[0] if self.titles([m[0]])[m[0]] is not None else None) if m else self.find(ref)
        if hit is None:
            self.unlinked[ref.strip()] = None
        return hit

    def note(self) -> dict:
        """没对上的 [[…]] 留成了普通文字，得让模型知道，不然它会以为链接好了。"""
        return {"unlinked": list(self.unlinked)[:50]} if self.unlinked else {}

    def parse(self, s: DbProperty, v):
        """把模型给的值变成存储形式；认不出来就说清楚哪里不对，让它自己改。"""
        def wrong(why: str):
            return bad("invalid_value", f"column {s.name!r} ({s.type}): {why}")
        if v is None or v == "" or v == []:
            return None
        if s.type == "text":
            return WIKI.sub(lambda m: f"[[{i}]]" if (i := self.link(m[1])) else m[0], str(v))
        if s.type == "number" and isinstance(v, str):
            if (n := parse_number(v)) is None:
                raise wrong(f"{v!r} is not a number")
            return n
        if s.type == "multi_select":
            return [str(x) for x in (v if isinstance(v, list) else [v])]
        if s.type in ("select", "status"):
            return str(v)
        if s.type == "checkbox":
            return v if isinstance(v, bool) else str(v).lower() in ("true", "yes", "1")
        if s.type == "date":
            d = v if isinstance(v, dict) else parse_date(str(v)) if not render.parse_when(str(v)) else {"start": str(v)}
            try:
                return clean("date", d or {})
            except (ApiError, KeyError, TypeError):
                raise wrong(f"{v!r} is not a date; use YYYY-MM-DD or {{\"start\", \"end\"}}") from None
        if s.type == "person":
            by = {k.lower(): i for i, (n, e) in self.users.items() for k in (n, e, i)}
            out = [by.get(str(x).strip().lower()) for x in (v if isinstance(v, list) else [v])]
            if None in out:
                raise wrong("no such member" + ("" if self.a.member_role(self.t.workspace_id) == "guest" else f"; members are {[n for n, _ in self.users.values()][:50]}"))
            return out
        if s.type in ("relation", "page_ref"):
            out, inside = [], (s.config or {}).get("database_id") if s.type == "relation" else None
            for x in v if isinstance(v, list) else [v]:
                ref = str(x.get("id") or x.get("title") if isinstance(x, dict) else x).strip().removeprefix("[[").removesuffix("]]").split("|")[0]
                m = ID.search(ref)
                hit = m[0] if m else self.find(ref, inside)
                if not hit:
                    raise wrong(f"nothing titled {ref!r}{' in the related database ' + inside if inside else ''}; create it first or pass an id")
                out.append(hit)
            return list(dict.fromkeys(out))
        if s.type == "files":
            return [{"name": x.rsplit("/", 1)[-1], "url": x} if isinstance(x, str) else x for x in (v if isinstance(v, list) else [v])]
        if s.type in COMPUTED | {"backlinks", "unique_id", "created_time", "created_by", "updated_time", "updated_by"}:
            raise wrong("this column is filled in automatically and cannot be set")
        return v

    def props_in(self, tx: Tx, did: str, values: dict[str, Any]) -> tuple[str | None, dict]:
        cols = _schema(self.db, tx.access, did)
        by = {s.name: s for s in cols} | {s.id: s for s in cols}
        if lost := [k for k in values if k not in by]:
            raise bad("unknown_property", f"no column named {lost}; columns are {[s.name for s in cols]}. Use add_columns to create one")
        return _props_in(tx, did, {by[k].id: (v if by[k].type == "title" else self.parse(by[k], v)) for k, v in values.items()})

    def doc(self, md: str) -> dict:
        """Markdown 变成正文。[[…]] 和文字正好是标题的页面链接，变成会跟着对方改名的链接。"""
        def swap(nodes: list[dict]) -> list[dict]:
            out: list[dict] = []
            for n in nodes:
                if n.get("content"):
                    n = {**n, "content": n["content"] if n["type"] == "codeBlock" else swap(n["content"])}
                marks = n.get("marks") or []
                if n.get("type") != "text" or any(m["type"] == "code" for m in marks):
                    out.append(n)
                    continue
                href = next((m["attrs"].get("href") or "" for m in marks if m["type"] == "link"), "")
                if m := re.search(r"/p/([0-9a-f]{32})", href):
                    out.append(mention(m[1], n["text"]) if self.titles([m[1]])[m[1]] == n["text"] else n)
                    continue
                at = 0
                for m in WIKI.finditer(n["text"]):
                    if pid := self.link(m[1]):
                        out += [{**n, "text": n["text"][at:m.start()]}] if m.start() > at else []
                        out.append(mention(pid, self.titles([pid])[pid]))
                        at = m.end()
                out += [{**n, "text": n["text"][at:]}] if n["text"][at:] else []
            return out
        js = markdown_in.parse(md)
        return {**js, "content": swap(js.get("content") or [])}


def mention(pid: str, label: str | None) -> dict:
    return {"type": "mention", "attrs": {"kind": "page", "id": pid, "label": label or ""}}


def iso(ms: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── 筛选、排序、汇总 ─────────────────────────────────────
class Condition(Args):
    column: str
    op: Literal["equals", "not_equals", "contains", "not_contains", "gt", "gte", "lt", "lte", "is_empty", "is_not_empty"]
    value: str | float | bool | None = Field(None, description="For people, options and links use the name or title; for dates an ISO date")


def flat(v) -> list:
    """一格的值拆成可比较的几个：链接按标题和编号都能比。"""
    if isinstance(v, dict):
        return [v["start"]] if "start" in v else [x for x in (v.get("title"), v.get("id"), v.get("name"), v.get("address")) if x]
    return [y for x in v for y in flat(x)] if isinstance(v, list) else [] if v is None else [v]


def match(v, c: Condition) -> bool:
    vals = flat(v)
    if c.op in ("is_empty", "is_not_empty"):
        return (not vals) == (c.op == "is_empty")
    if isinstance(c.value, bool) or isinstance(v, bool):
        same = bool(v) == (c.value if isinstance(c.value, bool) else str(c.value).lower() in ("true", "yes", "1"))
        return same == (c.op == "equals")
    want = str(c.value if c.value is not None else "").strip().lower()
    if c.op in ("equals", "not_equals", "contains", "not_contains"):
        num = parse_number(want)
        hit = any((x == num if isinstance(x, (int, float)) and num is not None else str(x).lower() == want or c.op.endswith("equals") and ISO_DAY.fullmatch(want) and str(x).startswith(want)) if c.op.endswith("equals") else want in str(x).lower() for x in vals)
        return hit != c.op.startswith("not")
    out = False
    for x in vals:
        a, b = (x, parse_number(want)) if isinstance(x, (int, float)) else (str(x)[:len(want)] if ISO_DAY.fullmatch(want) else str(x).lower(), want)
        if b is not None:
            out = out or {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[c.op]
    return out


ISO_DAY = re.compile(r"\d{4}-\d\d-\d\d")


def columns(cols: list[DbProperty], names: list[str]) -> dict[str, DbProperty]:
    by = {s.name: s for s in cols} | {s.id: s for s in cols}
    if lost := [n for n in names if n not in by or by[n].type in COMPUTED]:
        raise bad("unknown_property", f"cannot use column {lost}; usable columns are {[s.name for s in cols if s.type not in COMPUTED]}")
    return {n: by[n] for n in names}


def rows_of(c: Ctx, did: str, conds: list[Condition], cols: dict[str, DbProperty]):
    cursor = None
    while True:
        batch = _rows(c.db, c.a, did, cursor)
        for r in batch["rows"]:
            if r.get("is_template") or r.get("archived_at"):
                continue
            if all(match(r["title"] if cols[x.column].type == "title" else c.value(r, cols[x.column]), x) for x in conds):
                yield r
        cursor = batch["cursor"]
        if not cursor:
            return


# ── 工具 ─────────────────────────────────────────────────
class Search(Args):
    query: str = Field(min_length=1, max_length=300)
    kind: Literal["any", "page", "database", "row"] = "any"
    limit: int = Field(20, ge=1, le=50)


def search(c: Ctx, x: Search):
    ids = [i for i, _ in fts.search(c.db, c.t.workspace_id, x.query, 300)]
    names = c.titles(ids)
    info = {r.id: r for part in chunks(ids) for r in c.db.execute(select(Page.id, Page.kind, Page.db_id, Page.updated_at).where(Page.id.in_(part), Page.is_template.is_(False)))}
    kind = lambda r: "row" if r.db_id else r.kind  # noqa: E731
    want = x.query.strip().lower()
    hits = sorted((i for i in ids if i in info and names[i] is not None and not c.a.archived(i) and x.kind in ("any", kind(info[i]))), key=lambda i: (names[i] or "").lower() != want)
    texts = dict(c.db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_(hits[:x.limit]))).all())
    c.titles({info[i].db_id for i in hits[:x.limit] if info[i].db_id})
    return {"total": len(hits), "results": [{"id": i, "title": names[i], "kind": kind(info[i]), **({"database": {"id": info[i].db_id, "title": names[info[i].db_id]}} if info[i].db_id else {}), "updated_at": iso(info[i].updated_at), "snippet": snippet(texts.get(i, ""), x.query)} for i in hits[:x.limit]]}


class Browse(Args):
    parent: str | None = Field(None, description="List what is directly inside this page. Omit for the top level of the workspace")


def browse(c: Ctx, x: Browse):
    top = c.page(x.parent).id if x.parent else None
    ids = [i for i in c.a.preload_tree(c.t.workspace_id) if c.a.role(i) >= VIEW and not c.a.trashed(i) and not c.a.archived(i)]
    seen, kids = set(ids), Counter()
    up = {i: (n if (n := c.a.node(i).parent_id) in seen else None) for i in ids}
    for i in ids:
        kids[up[i]] += 1
    here = [i for i in ids if up[i] == top] if top is None or top in seen else [i for i in ids if c.a.node(i).parent_id == top]
    rows = {r["id"]: r for part in chunks(here) for r in serialize.pages_where(c.db, Page.id.in_(part), Page.is_template.is_(False))}
    listed = sorted(rows.values(), key=lambda r: (r["position"], r["id"]))
    return {"pages": [{"id": r["id"], "title": r["title"], "kind": r["kind"], "children": kids[r["id"]]} for r in listed[:300]], **({"more": len(listed) - 300} if len(listed) > 300 else {})}


class GetPage(Args):
    id: str = PageId
    offset: int = Field(0, ge=0, description="Start of the body text to return, for very long pages")


def get_page(c: Ctx, x: GetPage):
    p = c.page(x.id)
    if p.kind == "database":
        return get_database(c, GetDatabase(id=p.id))
    row = c.a.mask([serialize.page(p)])[0]
    meta = {"id": p.id, "title": p.title, "url": f"/p/{p.id}", "updated_at": iso(p.updated_at)}
    if p.db_id:
        meta |= {"database": {"id": p.db_id, "title": c.titles([p.db_id])[p.db_id]}, "properties": c.props(row, _schema(c.db, c.a, p.db_id))}
    elif p.parent_id:
        meta["parent"] = {"id": p.parent_id, "title": c.titles([p.parent_id])[p.parent_id]}
    text = c.body(p.id)
    if len(text) > x.offset + BODY:
        meta["next_offset"] = x.offset + BODY
    return meta, text[x.offset:x.offset + BODY]


class GetLinks(Args):
    id: str = PageId
    depth: int = Field(1, ge=1, le=3, description="How many hops to follow")


def get_links(c: Ctx, x: GetLinks):
    p = c.page(x.id)
    g = graph.build(c.db, c.a, c.t.workspace_id, p.id, x.depth)
    names = {n["id"]: n["title"] for n in g["nodes"]}
    return {"pages": [{"id": n["id"], "title": n["title"], **({"database": g["dbs"][n["db"]]["title"]} if n["db"] else {})} for n in g["nodes"]],
            "links": [{"from": names[s], "from_id": s, "to": names[t], "to_id": t} for s, t in g["edges"]], "truncated": g["more"]}


class GetDatabase(Args):
    id: str = PageId


def get_database(c: Ctx, x: GetDatabase):
    d = c.database(x.id)
    n = c.db.scalar(select(func.count()).select_from(Page).where(Page.db_id == d.id, Page.trashed_at.is_(None), Page.is_template.is_(False)))
    cols = _schema(c.db, c.a, d.id)
    full = c.a.role(d.id) >= VIEW and not c.a.guarded(d.id)
    rel = c.titles({(s.config or {}).get("database_id") for s in cols if s.type == "relation"} - {None})
    return {"id": d.id, "title": d.title, "url": f"/p/{d.id}", **({"rows": n} if full else {}), "columns": [{
        "name": s.name, "type": s.type, **({"description": s.description} if s.description else {}),
        **({"options": [o.get("name") for o in s.config.get("options", [])]} if s.type in ("select", "multi_select", "status") and s.config else {}),
        **({"database": {"id": s.config["database_id"], "title": rel.get(s.config["database_id"])}} if s.type == "relation" and (s.config or {}).get("database_id") else {}),
        **({"computed": True} if s.type in COMPUTED else {})} for s in cols]}


class QueryDatabase(Args):
    id: str = PageId
    where: list[Condition] = Field([], max_length=20, description="All conditions must hold")
    sort: str | None = Field(None, description="Column name; prefix with - for descending")
    columns: list[str] | None = Field(None, description="Only return these columns")
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0)


def query_database(c: Ctx, x: QueryDatabase):
    d = c.database(x.id)
    cols, key = _schema(c.db, c.a, d.id), (x.sort or "").removeprefix("-")
    used = columns(cols, [w.column for w in x.where] + ([key] if key else []) + (x.columns or []))
    rows = list(rows_of(c, d.id, x.where, used))
    if key:
        val = {r["id"]: flat(r["title"] if used[key].type == "title" else c.value(r, used[key])) for r in rows}
        full = [r for r in rows if val[r["id"]]]
        full.sort(key=lambda r: (0, v) if isinstance(v := val[r["id"]][0], (int, float)) else (1, str(v).lower()), reverse=x.sort.startswith("-"))
        rows = full + [r for r in rows if not val[r["id"]]]  # 空的总在最后
    show = [s for s in cols if not x.columns or s.name in x.columns or s.id in x.columns]
    page = rows[x.offset:x.offset + x.limit]
    return {"total": len(rows), "rows": [{"id": r["id"], "title": r["title"], **c.props(r, show)} for r in page], **({"next_offset": x.offset + x.limit} if len(rows) > x.offset + x.limit else {})}


class SummarizeDatabase(Args):
    id: str = PageId
    where: list[Condition] = Field([], max_length=20)
    group_by: str | None = Field(None, description="Column to group by. Rows with several values count in each group")
    by: Literal["value", "day", "month", "year"] = Field("value", description="For date columns: how to bucket the dates")
    numbers: list[str] = Field([], max_length=10, description="Number columns to sum, average, min and max")


def summarize_database(c: Ctx, x: SummarizeDatabase):
    d = c.database(x.id)
    used = columns(_schema(c.db, c.a, d.id), [w.column for w in x.where] + ([x.group_by] if x.group_by else []) + x.numbers)
    if off := [n for n in x.numbers if used[n].type != "number"]:
        raise bad("invalid_value", f"not number columns: {off}")
    cut, groups = {"value": None, "day": 10, "month": 7, "year": 4}[x.by], {}
    for r in rows_of(c, d.id, x.where, used):
        keys = [""]
        if x.group_by:
            s = used[x.group_by]
            v = r["title"] if s.type == "title" else c.value(r, s)
            keys = [i["title"] or "" for i in v] if isinstance(v, list) and v and isinstance(v[0], dict) and "title" in v[0] else [str(k)[:cut] for k in flat(v)] or [""]
        for k in dict.fromkeys(keys):
            g = groups.setdefault(k, {"count": 0, **{n: [] for n in x.numbers}})
            g["count"] += 1
            for n in x.numbers:
                if (v := c.value(r, used[n])) is not None:
                    g[n].append(v)
    stat = lambda l: {"sum": round(sum(l), 10), "average": round(sum(l) / len(l), 6), "min": min(l), "max": max(l), "filled": len(l)} if l else None  # noqa: E731
    out = [{**({"group": k or "(empty)"} if x.group_by else {}), "count": g["count"], **{n: stat(g[n]) for n in x.numbers}} for k, g in groups.items()]
    return {"groups": sorted(out, key=lambda g: g["group"] if x.by != "value" else -g["count"])[:300] if x.group_by else out or [{"count": 0}]}


class NewPage(Args):
    title: str = Field(max_length=2000)
    icon: str | None = Field(None, max_length=16, description="An emoji")
    properties: dict[str, Any] = Field({}, description="Only for rows: column name to value")
    markdown: str | None = Field(None, max_length=1_000_000, description="Body text")


class CreatePages(Args):
    database: str | None = Field(None, description="Id of the database to add rows to")
    parent: str | None = Field(None, description="Id of the page to put these pages under. Without database and parent they go to the user's private pages")
    pages: list[NewPage] = Field(min_length=1, max_length=100)


def create_pages(c: Ctx, x: CreatePages):
    if x.database and x.parent:
        raise bad("invalid_value", "give database or parent, not both")
    tx, out = Tx(c.db, c.t.workspace_id, c.t.user_id), []
    did = c.database(x.database, CONTENT).id if x.database else None
    parent = c.page(x.parent, EDIT) if x.parent else None
    if parent is not None and parent.kind == "database":
        raise bad("invalid_value", "that parent is a database; pass it as `database` to add rows")
    if not did and any(n.properties for n in x.pages):
        raise bad("invalid_value", "properties only apply to database rows")
    # 先把整批都建出来，再填属性和正文：这样同一批里不管先后，都能用 [[标题]] 互相链接
    names = {k for s in _schema(c.db, tx.access, did) if s.type == "title" for k in (s.name, s.id)} if did else set()
    made = [tx.page_create({"title": n.title or next((str(v) for k, v in n.properties.items() if k in names and v), ""), "icon": n.icon, "db_id": did, "parent_id": parent.id if parent is not None else None}) for n in x.pages]
    c.db.flush()
    for p, n in zip(made, x.pages):
        if n.properties and (props := c.props_in(tx, did, n.properties)[1]):
            tx._set_props(p, props, record=False)
        if n.markdown:
            ydoc.set_state(c.db, p.id, p.id, ydoc.from_json(c.doc(n.markdown)))
            derive.derive(c.db, p.id, c.t.user_id, quiet=True)
        out.append({"id": p.id, "title": p.title, "url": f"/p/{p.id}"})
    tx.finish()
    return {"created": out, **c.note()}


class UpdatePage(Args):
    id: str = PageId
    title: str | None = Field(None, max_length=2000)
    icon: str | None = Field(None, max_length=16)
    properties: dict[str, Any] = Field({}, description="Column name to new value; null clears it. Lists replace the old list")
    trashed: bool | None = Field(None, description="true moves it to the trash, where the user can restore it")


def update_page(c: Ctx, x: UpdatePage):
    if x.trashed is False:
        p = c.db.get(Page, m[0]) if (m := ID.search(x.id)) else None
        if p is None or p.workspace_id != c.t.workspace_id or c.a.role(p.id) < CONTENT:
            raise not_found(x.id)
    else:
        p = c.page(x.id, VIEW)
    tx, patch = Tx(c.db, c.t.workspace_id, c.t.user_id), {k: getattr(x, k) for k in ("title", "icon") if getattr(x, k) is not None}
    if x.trashed is not None:
        (tx.page_trash if x.trashed else tx.page_restore)({"id": p.id})
    if x.properties:
        if not p.db_id:
            raise bad("invalid_value", "this page is not a database row, so it has no properties")
        title, props = c.props_in(tx, p.db_id, x.properties)
        if title is not None:
            patch["title"] = title
        if props:
            tx.page_props({"id": p.id, "set": props})
    if patch:
        tx.page_update({"id": p.id, "set": patch})
    tx.finish()
    row = tx.access.mask([serialize.page(c.db.get(Page, p.id))])[0]
    return {"id": p.id, "title": row["title"], **({"properties": c.props(row, _schema(c.db, c.a, p.db_id))} if p.db_id else {}), **c.note()}


class WriteContent(Args):
    id: str = PageId
    markdown: str = Field(max_length=1_000_000)
    mode: Literal["append", "replace"] = Field("append", description="replace overwrites the whole body; the old text stays in the page history")


def write_content(c: Ctx, x: WriteContent):
    p = c.page(x.id, CONTENT)
    if p.kind == "database":
        raise bad("invalid_value", "a database has no body; use create_pages to add rows")
    write_body(c.db, p.id, c.doc(x.markdown), x.mode == "replace", c.t.user_id)
    return {"ok": True, "id": p.id, **c.note()}


class Column(Args):
    name: str = Field(min_length=1, max_length=200)
    type: Literal[TYPES]  # type: ignore[valid-type]
    options: list[str] = Field([], max_length=200, description="For select, multi_select and status")
    database: str | None = Field(None, description="For relation: id of the database it points to. page_ref links to any page and needs none")


def column_op(c: Ctx, x: Column) -> dict:
    conf: dict[str, Any] = {}
    if x.type in ("select", "multi_select"):
        pool = OptionPool({})
        for o in x.options:
            pool.id(o)
        conf = pool.result()
    elif x.type == "status":
        conf = {"options": status_options(x.options or c.words[2])}
    elif x.type == "relation":
        if not x.database:
            raise bad("invalid_value", f"column {x.name!r}: relation needs `database`")
        conf = {"database_id": c.database(x.database).id}
    return {"name": x.name, "type": x.type, "config": conf}


def _no_dup(names: list[str]) -> None:
    low = [n.lower() for n in names]
    if dup := sorted({n for n in names if low.count(n.lower()) > 1}):
        raise bad("invalid_value", f"column names must be unique: {dup}")


class CreateDatabase(Args):
    title: str = Field(max_length=2000)
    icon: str | None = Field(None, max_length=16)
    parent: str | None = Field(None, description="Page to put it under; omit for the user's private pages")
    title_column: str | None = Field(None, min_length=1, max_length=200, description="Name of the title column every database has, in the user's language. Do not repeat it in `columns`")
    view_name: str | None = Field(None, max_length=100, description="Name of the first view, in the user's language")
    columns: list[Column] = Field([], max_length=60, description="The other columns. If title_column is omitted and the first one is text, it becomes the title column")


def create_database(c: Ctx, x: CreateDatabase):
    # 模型常把标题列又当普通文字列列一遍：认出来并成一列，不留一列空的「名称」
    name, cols = x.title_column, x.columns
    if name is None and cols and cols[0].type == "text":
        name = cols[0].name
    name = name or c.words[0]
    cols = [k for k in cols if not (k.type == "text" and k.name.lower() == name.lower())]
    _no_dup([name, *(k.name for k in cols)])
    tx = Tx(c.db, c.t.workspace_id, c.t.user_id)
    p = tx.page_create({"title": x.title, "icon": x.icon, "kind": "database", "parent_id": c.page(x.parent, EDIT).id if x.parent else None, "view_name": x.view_name or c.words[1],
                        "properties": [{"id": "title", "name": name, "type": "title"}, *(column_op(c, k) for k in cols)]})
    tx.finish()
    c.db.flush()
    return get_database(Ctx(c.db, c.t), GetDatabase(id=p.id))


class AddColumns(Args):
    database: str = PageId
    columns: list[Column] = Field(min_length=1, max_length=60)


def add_columns(c: Ctx, x: AddColumns):
    d, tx = c.database(x.database, EDIT), Tx(c.db, c.t.workspace_id, c.t.user_id)
    have = {s.name.lower() for s in _schema(c.db, c.a, d.id)}
    if dup := [k.name for k in x.columns if k.name.lower() in have]:
        raise bad("invalid_value", f"columns already exist: {dup}")
    _no_dup([k.name for k in x.columns])
    for k in x.columns:
        tx.prop_create({"database_id": d.id, **column_op(c, k)})
    tx.finish()
    c.db.flush()
    return get_database(Ctx(c.db, c.t), GetDatabase(id=d.id))


# 名字: (函数, 参数, 标题, 说明, 会不会写入, 会不会覆盖原有内容)
TOOLS: dict[str, tuple[Callable, type[Args], str, str, bool, bool]] = {
    "search": (search, Search, "Search", "Full-text search over pages, databases and rows, including body text and cells.", False, False),
    "browse": (browse, Browse, "Browse pages", "List pages and databases in the sidebar tree, one level at a time. Rows are not listed; use query_database.", False, False),
    "get_page": (get_page, GetPage, "Read page", "Read a page or row: its properties and its body as Markdown.", False, False),
    "get_links": (get_links, GetLinks, "Follow links", "What links to a page, row or database and what it links to, up to 3 hops away.", False, False),
    "get_database": (get_database, GetDatabase, "Read database columns", "Columns, types and option names of a database. Call this before writing rows.", False, False),
    "query_database": (query_database, QueryDatabase, "Query rows", "List rows with filters, sorting and paging.", False, False),
    "summarize_database": (summarize_database, SummarizeDatabase, "Summarize rows", "Count rows and total number columns, optionally per group. Use this instead of reading every row to add things up.", False, False),
    "create_pages": (create_pages, CreatePages, "Create pages or rows", "Create up to 100 pages, or rows in a database. New select options are created as needed. Items may link each other with [[Title]] in any order.", True, False),
    "update_page": (update_page, UpdatePage, "Update page or row", "Change the title, icon or properties of a page or row, or move it to the trash. Only the given properties change.", True, True),
    "write_content": (write_content, WriteContent, "Write page body", "Append Markdown to a page, or replace the whole body.", True, True),
    "create_database": (create_database, CreateDatabase, "Create database", "Create a database (table) with the given columns.", True, False),
    "add_columns": (add_columns, AddColumns, "Add columns", "Add columns to a database.", True, False),
}


def describe(readonly: bool) -> list[dict]:
    return [{"name": k, "title": title, "description": text, "inputSchema": args.model_json_schema(),
             "annotations": {"title": title, "readOnlyHint": not writes, "destructiveHint": over, "idempotentHint": not writes, "openWorldHint": False}}
            for k, (_, args, title, text, writes, over) in TOOLS.items() if not (readonly and writes)]


def call(t: ApiToken, name: str, args: dict) -> tuple[list[str], bool]:
    """返回（几段文字，是不是出错）。用错了也当作结果返回，模型看得懂、能自己改。"""
    fn, model, _, _, writes, _ = TOOLS[name]
    if writes and t.readonly:
        return ["This token is read-only. Ask the user to create one that can write."], True
    try:
        x = model.model_validate(args)
        with write_session() if writes else read_session() as db:
            r = fn(Ctx(db, t), x)
    except ValidationError as e:
        return ["Invalid arguments: " + "; ".join(f"{'.'.join(map(str, i['loc']))}: {i['msg']}" for i in e.errors()[:8])], True
    except ApiError as e:
        return [f"{e.code}: {e.detail}" if e.detail else e.code], True
    meta, *text = r if isinstance(r, tuple) else (r,)
    return [json.dumps(meta, ensure_ascii=False, separators=(",", ":")), *text], False
