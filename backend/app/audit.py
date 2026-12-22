"""操作记录：谁在什么时候改了成员、权限、发布、令牌和规则，导出或彻底删除了什么。只增不改，到期自动清理。"""
from sqlalchemy import select

from .models import AuditEntry, Group, Page, Teamspace, User
from .perms import VIEW, Access
from .util import new_id, now

PAGE = 50


def log(db, ws_id: str | None, user_id: str, action: str, **data) -> None:
    """ws_id 为 None 表示整个服务器的事，只有服务器管理员看得到。"""
    db.add(AuditEntry(id=new_id(), workspace_id=ws_id, user_id=user_id, action=action, data={k: v for k, v in data.items() if v is not None}, created_at=now()))


def log_page(db, a: Access, user_id: str, action: str, pid: str, **data) -> None:
    log(db, a.node(pid).workspace_id, user_id, action, page=pid, **data)


def shared_title(db, a: Access, pid: str) -> str | None:
    """彻底删除后就无从判断谁能看，所以只记公开团队空间里的标题；私人页面和私密空间的标题不留给管理员。"""
    n, seen = a.node(pid), set()
    while n and n.parent_id and n.id not in seen:
        seen.add(n.id)
        n = a.node(n.parent_id)
    t = db.get(Teamspace, n.teamspace_id) if n and n.teamspace_id else None
    return (db.get(Page, pid).title or "") if t and t.access != "private" else None


def space(t: Teamspace) -> str | None:
    """私密团队空间的名字只有里面的人知道，记录里也不写。"""
    return t.name if t.access != "private" else None


def who(db, principal: str) -> dict:
    kind, _, ident = principal.partition(":")
    g = db.get(Group, ident) if kind == "group" else None
    return {"to": kind, "user": ident if kind == "user" else None, "name": g.name if g else None}


def entries(db, viewer: str, ws_id: str | None, before: str = "", kind: str = "") -> dict:
    where = [AuditEntry.workspace_id == ws_id if ws_id else AuditEntry.workspace_id.is_(None)]
    if before:
        where.append(AuditEntry.id < before)
    if kind:
        where.append(AuditEntry.action.startswith(kind + ".", autoescape=True))
    rows = list(db.scalars(select(AuditEntry).where(*where).order_by(AuditEntry.id.desc()).limit(PAGE)))
    pages = {r.data["page"] for r in rows if "page" in r.data}
    a = Access(db, viewer)
    a.preload(pages)
    titles = dict(db.execute(select(Page.id, Page.title).where(Page.id.in_({p for p in pages if a.role(p) >= VIEW}))).all())
    ids = {r.user_id for r in rows} | {r.data["user"] for r in rows if "user" in r.data}
    people = {i: {"id": i, "name": n, "avatar": v} for i, n, v in db.execute(select(User.id, User.name, User.avatar).where(User.id.in_(ids)))}
    return {"items": [{"id": r.id, "action": r.action, "by": people.get(r.user_id), "at": r.created_at,
                       "data": {**r.data, **({"user": people.get(r.data["user"])} if "user" in r.data else {}), **({"title": titles[r.data["page"]] or ""} if r.data.get("page") in titles else {})}} for r in rows],
            "more": len(rows) == PAGE}
