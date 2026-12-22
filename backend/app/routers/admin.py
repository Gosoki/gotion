"""实例管理（规则、用户、用量）与个人 API 令牌。"""
import secrets

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import security, settings
from ..config import IS_SQLITE
from ..db import write_session
from ..deps import Admin, CurUser, Db
from ..errors import bad, not_found
from ..models import ApiToken, File, Page, User, Workspace
from ..perms import Access
from ..util import new_id, now

router = APIRouter(prefix="/api")


@router.get("/admin/settings")
def get_settings(db: Db, _: Admin):
    return {"values": settings.get_all(db), "spec": {k: {"type": t.__name__, "default": d, "min": lo, "max": hi} for k, (t, d, lo, hi) in settings.SPEC.items()}}


@router.patch("/admin/settings")
def patch_settings(body: dict, _: Admin):
    with write_session() as db:
        try:
            return {"values": settings.update(db, body)}
        except ValueError as e:
            raise bad("invalid_value", str(e)) from e


@router.get("/admin/overview")
def overview(db: Db, _: Admin):
    return {"database": "SQLite" if IS_SQLITE else "PostgreSQL",
            "counts": {"users": db.scalar(select(func.count()).select_from(User)), "workspaces": db.scalar(select(func.count()).select_from(Workspace)), "pages": db.scalar(select(func.count()).select_from(Page)),
                       "files": db.scalar(select(func.count()).select_from(File)), "bytes": int(db.scalar(select(func.sum(File.size))) or 0)}}


@router.get("/admin/users")
def user_list(db: Db, _: Admin, q: str = "", after: int = 0, limit: int = 50):
    """按注册时间倒序分页；after 传上一页最后一个的 created_at。"""
    where = []
    if q.strip():
        s = q.strip().lower()
        where.append(func.lower(User.email).contains(s, autoescape=True) | func.lower(User.name).contains(s, autoescape=True))
    if after:
        where.append(User.created_at < after)
    limit = max(1, min(limit, 200))
    users = db.scalars(select(User).where(*where).order_by(User.created_at.desc()).limit(limit))
    return [{"id": u.id, "name": u.name, "email": u.email, "avatar": u.avatar, "is_admin": u.is_admin, "disabled": bool(u.disabled_at), "created_at": u.created_at, "totp": bool(u.totp_secret)} for u in users]


class UserPatch(BaseModel):
    is_admin: bool | None = None
    disabled: bool | None = None


@router.patch("/admin/users/{uid}")
def user_patch(uid: str, body: UserPatch, admin: Admin):
    if uid == admin.id:
        raise bad("cannot_change_self")
    with write_session() as db:
        u = db.get(User, uid)
        if u is None:
            raise not_found("user")
        if body.is_admin is not None:
            u.is_admin = body.is_admin
        if body.disabled is not None:
            u.disabled_at = now() if body.disabled else None
            if body.disabled:
                security.revoke_sessions(db, uid)
    return {"ok": True}


@router.post("/admin/users/{uid}/reset-link")
def reset_link(uid: str, _: Admin):
    with write_session() as db:
        if db.get(User, uid) is None:
            raise not_found("user")
        return {"token": security.new_reset(db, uid)}


# ── API 令牌 ─────────────────────────────────────────────
@router.get("/workspaces/{ws_id}/tokens")
def tokens(ws_id: str, db: Db, user: CurUser):
    Access(db, user.id).require_member(ws_id)
    return [{"id": t.id, "name": t.name, "prefix": t.prefix, "readonly": t.readonly, "created_at": t.created_at, "last_used_at": t.last_used_at}
            for t in db.scalars(select(ApiToken).where(ApiToken.workspace_id == ws_id, ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc()))]


class TokenBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    readonly: bool = False


@router.post("/workspaces/{ws_id}/tokens")
def token_create(ws_id: str, body: TokenBody, user: CurUser):
    raw = "gtn_" + secrets.token_urlsafe(32)
    with write_session() as db:
        Access(db, user.id).require_member(ws_id)
        db.add(ApiToken(id=new_id(), workspace_id=ws_id, user_id=user.id, name=body.name, prefix=raw[:10], token_hash=security.sha(raw), readonly=body.readonly, created_at=now()))
    return {"token": raw}  # 明文只在这里出现一次


@router.delete("/tokens/{tid}")
def token_delete(tid: str, user: CurUser):
    with write_session() as db:
        t = db.get(ApiToken, tid)
        if t is None or t.user_id != user.id:
            raise not_found("token")
        db.delete(t)
    return {"ok": True}
