"""收件箱。"""
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from ..db import write_session
from ..deps import CurUser, Db
from ..models import Notification, Page
from ..notify import serialize, unread_count
from ..perms import VIEW, Access
from ..util import now

router = APIRouter(prefix="/api")


@router.get("/workspaces/{ws_id}/inbox")
def inbox(ws_id: str, db: Db, user: CurUser, archived: bool = False, unread: bool = False, before: int | None = None):
    a = Access(db, user.id)
    a.require_member(ws_id)
    q = select(Notification).where(Notification.user_id == user.id, Notification.workspace_id == ws_id, Notification.archived_at.is_not(None) if archived else Notification.archived_at.is_(None))
    if unread:
        q = q.where(Notification.read_at.is_(None))
    if before:
        q = q.where(Notification.created_at < before)
    items = [serialize(n) for n in db.scalars(q.order_by(Notification.created_at.desc()).limit(50))]
    a.preload([n["page_id"] for n in items if n["page_id"]])
    titles = {i: (t, ic) for i, t, ic in db.execute(select(Page.id, Page.title, Page.icon).where(Page.id.in_({n["page_id"] for n in items if n["page_id"]})))}
    for n in items:
        if n["page_id"] in titles and a.role(n["page_id"]) >= VIEW:
            n["page_title"], n["page_icon"] = titles[n["page_id"]]
            if n["type"] == "access":  # 申请访问：已经有人放行了，就不用再处理
                n["granted"] = Access(db, n["actor_id"]).role(n["page_id"]) >= VIEW
    return {"items": items, "unread": unread_count(db, user.id, ws_id)}


class InboxAction(BaseModel):
    action: str = Field(pattern="^(read|unread|archive|unarchive)$")
    ids: list[str] | None = Field(None, max_length=1000)


@router.post("/workspaces/{ws_id}/inbox")
def inbox_action(ws_id: str, body: InboxAction, user: CurUser):
    values = {"read": {"read_at": now()}, "unread": {"read_at": None}, "archive": {"archived_at": now(), "read_at": now()}, "unarchive": {"archived_at": None}}[body.action]
    with write_session() as db:
        q = update(Notification).where(Notification.user_id == user.id, Notification.workspace_id == ws_id)
        if body.ids is not None:
            q = q.where(Notification.id.in_(body.ids))
        elif body.action == "read":
            q = q.where(Notification.read_at.is_(None))
        db.execute(q.values(**values))
        return {"unread": unread_count(db, user.id, ws_id)}
