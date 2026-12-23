"""记录 → 前端 JSON。省略空字段以压缩体积（万行数据库时差别明显）。"""
from sqlalchemy import select

from .models import Activity, DbProperty, DbView, Page, User

PAGE_COLS = (Page.id, Page.workspace_id, Page.parent_id, Page.db_id, Page.kind, Page.title, Page.icon, Page.cover, Page.props, Page.settings,
             Page.position, Page.teamspace_id, Page.owner_id, Page.inherit, Page.is_template, Page.num, Page.created_by, Page.created_at,
             Page.updated_by, Page.updated_at, Page.trashed_at, Page.trashed_by, Page.archived_at, Page.rev)
_NAMES = [c.key for c in PAGE_COLS]
_KEEP = {"id", "workspace_id", "parent_id", "kind", "title", "position", "created_by", "created_at", "updated_by", "updated_at", "rev"}


def page_row(row) -> dict:
    out = {}
    for k, v in zip(_NAMES, row):
        if k == "props" and not out.get("db_id"):
            continue  # 移出数据库的页面还留着原来的列值（移回去时用），但不对外给
        if k in _KEEP:
            out[k] = v
        elif k == "inherit":
            if not v:
                out[k] = False
        elif k == "settings":
            if v:
                v = {a: b for a, b in v.items() if not a.startswith("_")}  # 下划线开头的是服务端内部字段
                if v:
                    out[k] = v
        elif v:
            out[k] = v
    return out


def page(p: Page) -> dict:
    return page_row([getattr(p, k) for k in _NAMES])


def prop(p: DbProperty) -> dict:
    out = {"id": p.id, "database_id": p.database_id, "name": p.name, "type": p.type, "config": p.config or {}, "position": p.position}
    if p.description:
        out["description"] = p.description
    if p.deleted_at:
        out["deleted_at"] = p.deleted_at
    return out


def view(v: DbView) -> dict:
    return {"id": v.id, "database_id": v.database_id, "host_id": v.host_id, "name": v.name, "type": v.type, "config": v.config or {}, "position": v.position}


def activity(x: Activity, hide: set[str]) -> dict | None:
    """hide 是这个人看不到的列；属性改动里只剩隐藏列时整条不给。"""
    data = {k: v for k, v in x.data.items() if k not in hide} if x.type == "props" else x.data
    return None if x.type == "props" and not data else {"id": x.id, "type": x.type, "user_id": x.user_id, "data": data, "created_at": x.created_at}


def pages_where(db, *where, order=None, limit=None) -> list[dict]:
    q = select(*PAGE_COLS).where(*where)
    if order is not None:
        q = q.order_by(*order) if isinstance(order, (list, tuple)) else q.order_by(order)
    if limit:
        q = q.limit(limit)
    return [page_row(r) for r in db.execute(q)]


def people(db, rows: list[dict], props: list[dict], views: list[dict]) -> list[dict]:
    """给看不到成员名单的访客：这些条目里实际显示出来的人，只有名字和头像。"""
    kinds = {p["type"] for p in props}
    ids = {u for p in props if p["type"] == "person" for r in rows for u in (r.get("props") or {}).get(p["id"]) or []}
    if kinds & {"created_by", "updated_by"} or any(v["type"] == "feed" for v in views):
        ids |= {r[k] for r in rows for k in ("created_by", "updated_by")}
    return [{"id": i, "name": n, "avatar": a} for i, n, a in db.execute(select(User.id, User.name, User.avatar).where(User.id.in_(ids)))] if ids else []
