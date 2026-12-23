"""实例管理（规则、用户、用量）与个人 API 令牌。"""
import secrets

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import audit, backup, security, settings
from ..config import IS_SQLITE
from ..db import write_session
from ..deps import Admin, CurUser, Db
from ..errors import bad, not_found
from ..models import ApiToken, File, Page, Setting, User, Workspace
from ..perms import Access
from ..util import new_id, now

router = APIRouter(prefix="/api")


@router.get("/admin/settings")
def get_settings(db: Db, _: Admin):
    return {"values": settings.get_all(db), "spec": {k: {"type": t.__name__, "default": d, "min": lo, "max": hi} for k, (t, d, lo, hi) in settings.SPEC.items()}}


@router.patch("/admin/settings")
def patch_settings(body: dict, admin: Admin):
    with write_session() as db:
        try:
            old = settings.get_all(db)
            new = settings.update(db, body)
        except ValueError as e:
            raise bad("invalid_value", str(e)) from e
        for k in body:
            if new[k] != old[k] or (k in settings.SECRET and body[k] != settings.MASK):
                audit.log(db, None, admin.id, "server.setting", key=k, value=None if k in settings.SECRET else new[k])
        return {"values": new}


@router.get("/admin/overview")
def overview(db: Db, _: Admin):
    return {"database": "SQLite" if IS_SQLITE else "PostgreSQL",
            "counts": {"users": db.scalar(select(func.count()).select_from(User)), "workspaces": db.scalar(select(func.count()).select_from(Workspace)), "pages": db.scalar(select(func.count()).select_from(Page)),
                       "files": db.scalar(select(func.count()).select_from(File)), "bytes": int(db.scalar(select(func.sum(File.size))) or 0)}}


def _backups(db) -> dict:
    last = db.get(Setting, backup.STATUS)
    return {"dir": str(backup.BACKUP_DIR), "files": backup.MIRROR is not None, "last": last.value if last else None, "items": backup.entries()} if IS_SQLITE else {"dir": None}


@router.get("/admin/backups")
def backups(db: Db, _: Admin):
    return _backups(db)


@router.post("/admin/backups")
def backup_now(admin: Admin):
    if not IS_SQLITE:
        raise not_found("backup")
    backup.run()
    with write_session() as db:
        audit.log(db, None, admin.id, "server.backup")
        return _backups(db)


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
            audit.log(db, None, admin.id, "server.admin", user=uid, on=body.is_admin)
        if body.disabled is not None:
            u.disabled_at = now() if body.disabled else None
            audit.log(db, None, admin.id, "server.disable", user=uid, on=body.disabled)
            if body.disabled:
                security.revoke_sessions(db, uid)
    return {"ok": True}


@router.post("/admin/users/{uid}/reset-link")
def reset_link(uid: str, admin: Admin):
    with write_session() as db:
        if db.get(User, uid) is None:
            raise not_found("user")
        audit.log(db, None, admin.id, "server.reset", user=uid)
        return {"token": security.new_reset(db, uid)}


@router.get("/admin/audit")
def server_audit(db: Db, admin: Admin, before: str = "", kind: str = ""):
    return audit.entries(db, admin.id, None, before, kind)


@router.get("/workspaces/{ws_id}/audit")
def workspace_audit(ws_id: str, db: Db, user: CurUser, before: str = "", kind: str = ""):
    Access(db, user.id).require_member(ws_id, "owner", "admin")
    return audit.entries(db, user.id, ws_id, before, kind)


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
        audit.log(db, ws_id, user.id, "token.create", name=body.name, readonly=body.readonly)
    return {"token": raw}  # 明文只在这里出现一次


@router.delete("/tokens/{tid}")
def token_delete(tid: str, user: CurUser):
    with write_session() as db:
        t = db.get(ApiToken, tid)
        if t is None or t.user_id != user.id:
            raise not_found("token")
        audit.log(db, t.workspace_id, user.id, "token.revoke", name=t.name)
        db.delete(t)
    return {"ok": True}
