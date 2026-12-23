"""站内通知与页面动态。"""
from sqlalchemy import func, select

from . import events
from .models import Activity, Notification, Page, Subscription
from .perms import VIEW, Access
from .util import new_id, now


def notify(db, *, user_id: str, workspace_id: str, type: str, page_id: str | None, actor_id: str | None, data: dict | None = None) -> None:
    if user_id == actor_id:
        return
    if page_id:
        if Access(db, user_id).role(page_id) < VIEW:
            return  # 没有权限的人不会收到（否则通知会泄露标题与内容）
        sub = db.get(Subscription, (user_id, page_id))
        if sub and type != "access" and (sub.level == "off" or (sub.level == "mentions" and type == "comment")):
            return
    n = Notification(id=new_id(), user_id=user_id, workspace_id=workspace_id, type=type, page_id=page_id, actor_id=actor_id, data=data or {}, created_at=now())
    db.add(n)
    db.flush()
    events.emit(db, f"user:{user_id}", {"type": "notification", "workspace_id": workspace_id, "notification": serialize(n)})


def serialize(n: Notification) -> dict:
    return {"id": n.id, "workspace_id": n.workspace_id, "type": n.type, "page_id": n.page_id, "actor_id": n.actor_id, "data": n.data, "created_at": n.created_at,
            "read_at": n.read_at, "archived_at": n.archived_at}


def unread_count(db, user_id: str, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.workspace_id == workspace_id, Notification.read_at.is_(None), Notification.archived_at.is_(None))) or 0


def activity(db, workspace_id: str, page_id: str, user_id: str | None, type: str, data: dict | None = None, merge_ms: int = 600_000) -> None:
    """记录页面动态；同一人十分钟内的同类操作合并成一条。"""
    data, p = data or {}, db.get(Page, page_id)
    did = (p.db_id or (p.id if p.kind == "database" else None)) if p else None
    if merge_ms:
        last = db.scalars(select(Activity).where(Activity.page_id == page_id).order_by(Activity.created_at.desc()).limit(1)).first()
        if last and last.type == type and last.user_id == user_id and last.db_id == did and now() - last.created_at < merge_ms:
            if type == "props":
                merged = dict(last.data)
                for k, (old, new) in data.items():
                    merged[k] = [merged[k][0] if k in merged else old, new]
                last.data = merged
            last.created_at = now()
            return
    db.add(Activity(id=new_id(), workspace_id=workspace_id, page_id=page_id, db_id=did, user_id=user_id, type=type, data=data, created_at=now()))
