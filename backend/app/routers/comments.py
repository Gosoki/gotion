"""评论：讨论串、回复、表情回应、解决。只要有评论权限就能用，不会改动正文。"""
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .. import events
from ..db import write_session
from ..deps import CurUser, Db
from ..errors import bad, forbidden, not_found
from ..models import Comment, CustomEmoji, DbProperty, Discussion, DiscussionMute, Member, Page, Reaction
from ..notify import notify
from ..perms import COMMENT, EDIT, VIEW, Access
from ..util import new_id, now, valid_id

router = APIRouter(prefix="/api")


def _body(b: list[dict]) -> list[dict]:
    out = []
    for s in b[:500]:
        if s.get("t") == "text" and s.get("v"):
            out.append({"t": "text", "v": str(s["v"])[:10_000]})
        elif s.get("t") in ("user", "page") and valid_id(s.get("id")):
            out.append({"t": s["t"], "id": s["id"], "v": str(s.get("v") or "")[:200]})
        elif s.get("t") == "file" and str(s.get("url", "")).startswith("/api/files/"):
            out.append({"t": "file", "url": s["url"][:600], "name": str(s.get("name") or "")[:300], "mime": str(s.get("mime") or "")[:100]})
    if not any(x["t"] != "text" or x["v"].strip() for x in out):
        raise bad("empty_comment")
    return out


def plain(b: list[dict]) -> str:
    return "".join(("@" if x["t"] == "user" else "") + (x.get("v") or x.get("name") or "") for x in b)[:300]


def load(db, page_id: str, ids: list[str] | None = None) -> list[dict]:
    q = select(Discussion).where(Discussion.page_id == page_id)
    if ids is not None:
        q = q.where(Discussion.id.in_(ids))
    ds = list(db.scalars(q.order_by(Discussion.created_at)))
    did = [d.id for d in ds]
    cs = list(db.scalars(select(Comment).where(Comment.discussion_id.in_(did)).order_by(Comment.created_at))) if did else []
    rs = db.execute(select(Reaction.comment_id, Reaction.emoji, Reaction.user_id).where(Reaction.comment_id.in_([c.id for c in cs]))).all() if cs else []
    react: dict[str, dict[str, list]] = {}
    for c, e, u in rs:
        react.setdefault(c, {}).setdefault(e, []).append(u)
    by: dict[str, list] = {}
    for c in cs:
        by.setdefault(c.discussion_id, []).append({"id": c.id, "author_id": c.author_id, "body": c.body, "created_at": c.created_at, "edited_at": c.edited_at, "reactions": react.get(c.id, {})})
    return [{"id": d.id, "page_id": d.page_id, "anchor": d.anchor, "quote": d.quote, "created_by": d.created_by, "created_at": d.created_at, "resolved_at": d.resolved_at, "resolved_by": d.resolved_by,
             "comments": by.get(d.id, [])} for d in ds]


def _column(db, page_id: str, anchor: dict | None) -> tuple[str, str] | None:
    """挂在某个属性上的讨论 → (数据库, 列)。那一列对谁隐藏，讨论也对谁隐藏。

    数据库记在讨论里：条目搬到别的表之后，仍按留言时那一列的权限算。"""
    return (anchor["db"], anchor["prop"]) if anchor and anchor.get("prop") else None


def _hidden(db, a: Access, page_id: str, anchor: dict | None) -> bool:
    on = _column(db, page_id, anchor)
    return bool(on) and bool(a.unseen(on[0], page_id, {on[1]}))


def _push(db, page_id: str, did: str) -> dict | None:
    db.flush()
    d = (load(db, page_id, [did]) or [None])[0]
    on = _column(db, page_id, d and d["anchor"])
    events.emit(db, f"page:{page_id}", {"type": "discussion", "page_id": page_id, "id": did, "discussion": d, **({"mask": on[0], "prop": on[1]} if on else {})})
    return d


def open_counts(db, a: Access, *where) -> dict[str, int]:
    """每一页未解决的讨论数。挂在隐藏列上的不算，否则角标有数字、点开却是空的。"""
    on = Discussion.anchor["prop"].as_string()
    live = select(Discussion.page_id).where(Discussion.resolved_at.is_(None), *where)
    out = dict(db.execute(live.add_columns(func.count()).where(on.is_(None)).group_by(Discussion.page_id)).all())
    for pid, anchor in db.execute(live.add_columns(Discussion.anchor).where(on.is_not(None))):
        if not _hidden(db, a, pid, anchor):
            out[pid] = out.get(pid, 0) + 1
    return out


@router.get("/pages/{pid}/discussions")
def discussions(pid: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    a.require_live(pid, COMMENT if a.outsider(pid) else VIEW)  # 公开页面的内部讨论不给外部访客看
    muted = set(db.scalars(select(DiscussionMute.discussion_id).join(Discussion, Discussion.id == DiscussionMute.discussion_id).where(DiscussionMute.user_id == user.id, Discussion.page_id == pid)))
    return [{**d, "muted": d["id"] in muted} for d in load(db, pid) if not _hidden(db, a, pid, d["anchor"])]


@router.get("/databases/{did}/comment-counts")
def comment_counts(did: str, db: Db, user: CurUser):
    """数据库视图里每一行的未解决评论数。"""
    a = Access(db, user.id)
    a.require_live(did, COMMENT if a.outsider(did) else VIEW)
    out = open_counts(db, a, Discussion.page_id.in_(select(Page.id).where(Page.db_id == did)))
    a.preload(out)
    return {i: n for i, n in out.items() if a.role(i) >= VIEW}


class DiscussionCreate(BaseModel):
    id: str
    anchor: dict | None = None
    quote: str | None = Field(None, max_length=2000)
    body: list[dict]


def _notify(db, page: Page, d: Discussion, c: Comment, reply: bool) -> None:
    mentioned = {x["id"] for x in c.body if x["t"] == "user"}
    members = set(db.scalars(select(Member.user_id).where(Member.workspace_id == page.workspace_id)))
    data = {"title": page.title, "text": plain(c.body), "discussion_id": d.id}
    sees = lambda u: not _hidden(db, Access(db, u), page.id, d.anchor)  # noqa: E731
    for u in filter(sees, mentioned & members):
        notify(db, user_id=u, workspace_id=page.workspace_id, type="mention", page_id=page.id, actor_id=c.author_id, data=data)
    others = set(db.scalars(select(Comment.author_id).where(Comment.discussion_id == d.id))) | {page.created_by}
    muted = set(db.scalars(select(DiscussionMute.user_id).where(DiscussionMute.discussion_id == d.id)))
    for u in filter(sees, (others & members) - mentioned - muted):
        notify(db, user_id=u, workspace_id=page.workspace_id, type="reply" if reply else "comment", page_id=page.id, actor_id=c.author_id, data=data)


@router.post("/pages/{pid}/discussions")
def discussion_create(pid: str, body: DiscussionCreate, user: CurUser):
    if not valid_id(body.id):
        raise bad("invalid_id")
    if body.anchor is not None and len(str(body.anchor)) > 4000:
        raise bad("too_large")
    with write_session() as db:
        a = Access(db, user.id)
        a.require(pid, COMMENT)
        page, prop = db.get(Page, pid), (body.anchor or {}).get("prop")
        if prop is not None and (not page.db_id or db.get(DbProperty, (page.db_id, str(prop))) is None or prop in a.hidden(page.db_id)):
            raise bad("unknown_property")
        anchor = {"prop": prop, "db": page.db_id} if prop is not None else body.anchor
        d = Discussion(id=body.id, page_id=pid, anchor=anchor, quote=body.quote, created_by=user.id, created_at=now())
        db.add(d)
        db.flush()
        c = Comment(id=new_id(), discussion_id=d.id, author_id=user.id, body=_body(body.body), created_at=now())
        db.add(c)
        db.flush()
        _notify(db, page, d, c, False)
        return _push(db, pid, d.id)


def _disc(db, did: str, user, need: int) -> tuple[Discussion, Page, Access]:
    d = db.get(Discussion, did)
    if d is None:
        raise not_found("discussion")
    a = Access(db, user.id)
    a.require(d.page_id, need)
    if _hidden(db, a, d.page_id, d.anchor):
        raise not_found("discussion")
    return d, db.get(Page, d.page_id), a


class CommentBody(BaseModel):
    body: list[dict]


@router.post("/discussions/{did}/comments")
def comment_add(did: str, body: CommentBody, user: CurUser):
    with write_session() as db:
        d, page, _ = _disc(db, did, user, COMMENT)
        c = Comment(id=new_id(), discussion_id=did, author_id=user.id, body=_body(body.body), created_at=now())
        db.add(c)
        if d.resolved_at:
            d.resolved_at = d.resolved_by = None
        db.flush()
        _notify(db, page, d, c, True)
        return _push(db, page.id, did)


class ResolveBody(BaseModel):
    resolved: bool


@router.put("/discussions/{did}/resolve")
def resolve(did: str, body: ResolveBody, user: CurUser):
    with write_session() as db:
        d, page, _ = _disc(db, did, user, COMMENT)
        d.resolved_at, d.resolved_by = (now(), user.id) if body.resolved else (None, None)
        return _push(db, page.id, did)


class MuteBody(BaseModel):
    muted: bool


@router.put("/discussions/{did}/mute")
def mute(did: str, body: MuteBody, user: CurUser):
    """只影响自己：不再收到这个讨论串的回复通知，被点名除外。"""
    with write_session() as db:
        _disc(db, did, user, VIEW)
        have = db.get(DiscussionMute, (user.id, did))
        if body.muted and have is None:
            db.add(DiscussionMute(user_id=user.id, discussion_id=did))
        elif not body.muted and have:
            db.delete(have)
    return {"muted": body.muted}


def _comment(db, cid: str, user) -> tuple[Comment, Discussion, Page, Access]:
    c = db.get(Comment, cid)
    if c is None:
        raise not_found("comment")
    return c, *_disc(db, c.discussion_id, user, COMMENT)


@router.put("/comments/{cid}")
def comment_edit(cid: str, body: CommentBody, user: CurUser):
    with write_session() as db:
        c, d, page, _ = _comment(db, cid, user)
        if c.author_id != user.id:
            raise forbidden()
        c.body, c.edited_at = _body(body.body), now()
        return _push(db, page.id, d.id)


@router.delete("/comments/{cid}")
def comment_delete(cid: str, user: CurUser):
    with write_session() as db:
        c, d, page, a = _comment(db, cid, user)
        if c.author_id != user.id and a.role(page.id) < EDIT:
            raise forbidden()
        db.delete(c)
        db.flush()
        if not db.scalar(select(func.count()).select_from(Comment).where(Comment.discussion_id == d.id)):
            db.execute(delete(Discussion).where(Discussion.id == d.id))
            db.expire_all()
        return _push(db, page.id, d.id)


class ReactBody(BaseModel):
    emoji: str = Field(min_length=1, max_length=500)


@router.post("/comments/{cid}/react")
def react(cid: str, body: ReactBody, user: CurUser):
    with write_session() as db:
        c, d, page, _ = _comment(db, cid, user)
        if len(body.emoji) > 16 and not db.scalar(select(CustomEmoji.id).where(CustomEmoji.workspace_id == page.workspace_id, CustomEmoji.url == body.emoji).limit(1)):
            raise bad("invalid_value", "emoji")
        r = db.get(Reaction, (cid, user.id, body.emoji))
        if r:
            db.delete(r)
        else:
            db.add(Reaction(comment_id=cid, user_id=user.id, emoji=body.emoji))
        return _push(db, page.id, d.id)
