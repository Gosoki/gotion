"""公开 REST API（/api/v1）：用个人令牌访问，权限与令牌所有者一致。"""
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import derive, events, fts, markdown_in, render, security, serialize, ydoc
from ..db import write_session
from ..deps import Db
from ..errors import ApiError, bad
from ..models import ApiToken, DbProperty, Page, User
from ..ops import Tx
from ..perms import CONTENT, VIEW, Access
from ..util import new_id, now
from ..values import OptionPool, from_plain, to_plain
from ..wikilinks import Linker
from .pages import database_bundle

router = APIRouter(prefix="/api/v1", tags=["public"])


def token_auth(db: Db, authorization: Annotated[str, Header()] = "") -> ApiToken:
    raw = authorization.removeprefix("Bearer ").strip()
    t = db.scalars(select(ApiToken).where(ApiToken.token_hash == security.sha(raw))).first() if raw else None
    u = db.get(User, t.user_id) if t else None
    if t is None or u is None or u.disabled_at:
        raise ApiError(401, "unauthorized")
    db.commit()  # 归还连接，下面写入时不会一个线程占着两条
    if not t.last_used_at or now() - t.last_used_at > 60_000:
        with write_session() as w:
            w.get(ApiToken, t.id).last_used_at = now()
    return t


Token = Annotated[ApiToken, Depends(token_auth)]


def writable(t: Token) -> ApiToken:
    if t.readonly:
        raise ApiError(403, "forbidden", "token is read-only")
    return t


WriteToken = Annotated[ApiToken, Depends(writable)]


def _access(db, t: ApiToken, pid: str, need: int) -> Page:
    a = Access(db, t.user_id)
    a.require(pid, need)
    p = db.get(Page, pid)
    if p.workspace_id != t.workspace_id or a.trashed(pid):
        raise ApiError(404, "not_found")
    return p


def _friendly(row: dict, schema: list[DbProperty]) -> dict:
    """属性以名称为键，选项输出为名称，方便脚本直接使用。"""
    out = {}
    for s in schema:
        v = row.get("props", {}).get(s.id)
        if s.type == "title":
            out[s.name] = row["title"]
        elif s.type in ("select", "status"):
            out[s.name] = to_plain(s.type, v, s.config or {}, {}, {}) or None
        elif s.type == "multi_select":
            names = {o["id"]: o["name"] for o in (s.config or {}).get("options", [])}
            out[s.name] = [names[i] for i in v or [] if i in names]
        elif s.type == "unique_id":
            out[s.name] = row.get("num")
        elif s.type == "checkbox":
            out[s.name] = bool(v)
        elif s.type not in ("formula", "rollup", "button", "backlinks"):
            out[s.name] = {"created_time": row["created_at"], "updated_time": row["updated_at"], "created_by": row["created_by"], "updated_by": row["updated_by"]}.get(s.type, v)
    return out


def _schema(db, a: Access, did: str) -> list[DbProperty]:
    hide = a.hidden(did)
    return [s for s in db.scalars(select(DbProperty).where(DbProperty.database_id == did, DbProperty.deleted_at.is_(None)).order_by(DbProperty.position)) if s.id not in hide]


def _page_out(db, a: Access, p: Page) -> dict:
    row = serialize.page(p)
    out = {k: row.get(k) for k in ("id", "title", "icon", "cover", "kind", "parent_id", "created_at", "updated_at")}
    if p.db_id:
        out["database_id"], out["properties"] = p.db_id, _friendly(row, _schema(db, a, p.db_id))
    return out


def _body(tx: Tx, md: str) -> dict:
    """Markdown 里的 [[标题]] 也变成链接。"""
    return Linker(tx.db, tx.access, tx.ws).doc(markdown_in.parse(md))


def _props_in(tx: Tx, did: str, values: dict[str, Any]) -> tuple[str | None, dict]:
    title, out = None, {}
    hide = tx.access.hidden(did)
    schema = {k: s for k, s in tx.schema(did).items() if not s.deleted_at and k not in hide}
    names = {s.name: s for s in schema.values()}
    for k, v in values.items():
        s = names.get(k) or schema.get(k)
        if s is None:
            raise bad("unknown_property", k)
        if s.type == "title":
            title = str(v or "")
        elif s.type in ("select", "status", "multi_select") and v:
            pool = OptionPool(s.config)
            ids = {o["id"] for o in pool.options}
            conv = lambda x: x if x in ids else pool.id(str(x))  # noqa: E731
            out[s.id] = [conv(x) for x in v] if s.type == "multi_select" else conv(v)
            fresh = [o for o in pool.options if o["id"] not in ids]
            if fresh:
                tx.prop_options({"database_id": did, "id": s.id, "upsert": fresh})
        elif s.type == "text" and isinstance(v, str):
            out[s.id] = Linker(tx.db, tx.access, tx.ws).cell(v)
        elif s.type == "date" and isinstance(v, str):
            out[s.id] = from_plain("date", v)
        else:
            out[s.id] = v
    return title, out


@router.get("/search")
def api_search(db: Db, t: Token, q: str, limit: int = 20):
    a = Access(db, t.user_id)
    ids = [i for i, _ in fts.search(db, t.workspace_id, q, 200)]
    a.preload(ids)
    ids = [i for i in ids if a.role(i) >= VIEW and not a.trashed(i)][: max(1, min(limit, 100))]
    return {"results": [_page_out(db, a, db.get(Page, i)) for i in ids]}


@router.get("/pages/{pid}")
def api_page(pid: str, db: Db, t: Token, content: bool = True):
    p = _access(db, t, pid, VIEW)
    out = _page_out(db, Access(db, t.user_id), p)
    if content:
        out["markdown"] = render.to_markdown(ydoc.original(ydoc.to_json(ydoc.load_state(db, pid))))
    return out


class PageIn(BaseModel):
    title: str = ""
    icon: str | None = None
    parent_id: str | None = None
    database_id: str | None = None
    teamspace_id: str | None = None
    properties: dict[str, Any] = {}
    markdown: str | None = Field(None, max_length=2_000_000)


@router.post("/pages", status_code=201)
def api_page_create(body: PageIn, t: WriteToken):
    with write_session() as db:
        tx, pid = Tx(db, t.workspace_id, t.user_id), new_id()
        op = {"id": pid, "title": body.title, "icon": body.icon, "parent_id": body.parent_id, "teamspace_id": body.teamspace_id}
        if body.markdown:
            op["content"] = _body(tx, body.markdown)
        if body.database_id:
            title, props = _props_in(tx, tx.database(body.database_id, CONTENT).id, body.properties)
            op |= {"db_id": body.database_id, "props": props, "title": title or body.title}
        p = tx.page_create(op)
        tx.finish()
        return _page_out(db, tx.access, p)


class PagePatch(BaseModel):
    title: str | None = None
    icon: str | None = None
    properties: dict[str, Any] | None = None
    trashed: bool | None = None


@router.patch("/pages/{pid}")
def api_page_update(pid: str, body: PagePatch, t: WriteToken):
    with write_session() as db:
        p = _access(db, t, pid, VIEW)
        tx = Tx(db, t.workspace_id, t.user_id)
        patch = {k: getattr(body, k) for k in ("title", "icon") if k in body.model_fields_set}
        if body.properties and p.db_id:
            title, props = _props_in(tx, p.db_id, body.properties)
            if title is not None:
                patch["title"] = title
            tx.page_props({"id": pid, "set": props})
        if patch:
            tx.page_update({"id": pid, "set": patch})
        if body.trashed is not None:
            (tx.page_trash if body.trashed else tx.page_restore)({"id": pid})
        tx.finish()
        return _page_out(db, tx.access, db.get(Page, pid))


def write_body(db, pid: str, js: dict, replace: bool, user_id: str) -> None:
    """接在后面或整篇换掉，正在编辑的人会实时看到。整篇换掉前先存一个历史版本。"""
    db.get(Page, pid, with_for_update=True)
    ydoc.ensure_doc(db, pid, pid)
    if replace:
        derive.derive(db, pid, user_id, force_version=True)
    state = ydoc.load_state(db, pid)
    data = ydoc.replace_content(state, js) if replace else ydoc.append_content(state, js["content"])
    ydoc.append_update(db, pid, data, user_id)
    events.emit(db, f"doc:{pid}", {"type": "doc", "kind": 2, "doc": pid, "data": data, "origin": None})
    derive.derive(db, pid, user_id, force_version=replace)


class MdIn(BaseModel):
    markdown: str = Field(max_length=2_000_000)
    mode: str = Field("append", pattern="^(append|replace)$")


@router.post("/pages/{pid}/content")
def api_content(pid: str, body: MdIn, t: WriteToken):
    with write_session() as db:
        _access(db, t, pid, CONTENT)
        write_body(db, pid, _body(Tx(db, t.workspace_id, t.user_id), body.markdown), body.mode == "replace", t.user_id)
    return {"ok": True}


@router.get("/databases/{did}")
def api_database(did: str, db: Db, t: Token):
    p = _access(db, t, did, VIEW)
    if p.kind != "database":
        raise bad("not_a_database")
    a = Access(db, t.user_id)
    b = database_bundle(db, a, did)
    return {**_page_out(db, a, p), "properties": [{k: s.get(k) for k in ("id", "name", "type", "config")} for s in b["props"] if not s.get("deleted_at")]}


class QueryIn(BaseModel):
    filter: dict[str, Any] = Field({}, description="按属性名精确匹配，例如 {\"状态\": \"进行中\"}")
    limit: int = Field(100, ge=1, le=500)
    after: str | None = None


@router.post("/databases/{did}/query")
def api_query(did: str, body: QueryIn, db: Db, t: Token):
    from .databases import _rows
    _access(db, t, did, VIEW)
    a = Access(db, t.user_id)
    schema, out, cursor = _schema(db, a, did), [], body.after
    while len(out) < body.limit:
        batch = _rows(db, a, did, cursor)
        for r in batch["rows"]:
            cursor = f"{r['position']}~{r['id']}"
            if r.get("is_template"):
                continue
            f = _friendly(r, schema)
            if all((v in f[k] if isinstance(f.get(k), list) else f.get(k) == v) for k, v in body.filter.items()):
                out.append({"id": r["id"], "icon": r.get("icon"), "created_at": r["created_at"], "updated_at": r["updated_at"], "properties": f})
                if len(out) == body.limit:
                    return {"results": out, "after": cursor}
        if not batch["cursor"]:
            break
        cursor = batch["cursor"]
    return {"results": out, "after": None}
