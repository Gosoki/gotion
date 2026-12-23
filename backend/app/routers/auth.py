"""注册、登录、账号设置、设备会话、两步验证。"""
import re

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .. import ai, audit, legacy, oidc, security, settings
from ..db import read_session, write_session
from ..deps import CurUser, Db, OptUser
from ..errors import ApiError, bad
from ..models import Invite, Member, Page, Passkey, PasswordReset, User, UserSession, Workspace
from ..perms import FULL, Access
from ..util import new_id, now

router = APIRouter(prefix="/api")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Q15 = 15 * 60_000


def me(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "avatar": u.avatar, "settings": u.settings or {}, "is_admin": u.is_admin, "totp": bool(u.totp_secret), "has_password": bool(u.password_hash), "created_at": u.created_at}


def _password(pw: str) -> str:
    if len(pw) < 8:
        raise bad("password_too_short")
    if len(pw) > 256:
        raise bad("password_too_long")
    return pw


def confirm(user: User, request: Request, password: str) -> None:
    with read_session() as db:
        ok = security.confirm(db, user, request, password)
    if not ok:
        raise bad("wrong_password" if user.password_hash else "relogin_required")


@router.get("/boot")
def boot(db: Db, user: OptUser):
    first = db.scalar(select(User.id).limit(1)) is None
    out = {"user": None, "workspaces": [], "first_run": first, "allow_signup": first or settings.get(db, "allow_signup"), "has_legacy": first and legacy.available(),
           "sso": (settings.get(db, "oidc_name") or "SSO") if oidc.enabled(db) else "",
           "map": {k: settings.get(db, f"map_{k}") for k in ("tiles", "attribution", "link")} | {"search": bool(settings.get(db, "map_geocoder"))}}
    if user:
        rows = db.execute(select(Workspace, Member.role).join(Member, Member.workspace_id == Workspace.id).where(Member.user_id == user.id).order_by(Member.created_at)).all()
        out["user"] = me(user)
        out["workspaces"] = [{"id": w.id, "name": w.name, "icon": w.icon, "role": r} for w, r in rows]
        out["allow_workspace_create"] = user.is_admin or settings.get(db, "allow_workspace_create")
        out["ai"], out["stt"] = ai.enabled(db), bool(settings.get(db, "stt_url"))
        out["max_upload_mb"] = settings.get(db, "max_upload_mb")
    return out


def create_user(db, email: str, name: str, pw: str, *, invite: Invite | None, workspace="", locale="zh", tz_offset=0, first=False) -> tuple[User, str]:
    """建账号，并让他有一个能待的工作区：有邀请就加入，没有就新建。返回 (账号, 工作区 id)。"""
    u = User(id=new_id(), email=email, name=name, password_hash=pw, settings={"locale": locale, "tz_offset": max(-840, min(840, tz_offset))}, is_admin=first, created_at=now())
    db.add(u)
    db.flush()
    if invite:
        return u, accept_invite(db, invite, u)
    from .workspaces import create_workspace
    ws_id = create_workspace(db, u, workspace.strip() or name, locale).id
    if first and legacy.available():
        legacy.import_into(db, ws_id, u.id, locale)
    return u, ws_id


class Register(BaseModel):
    email: str = Field(max_length=320)
    name: str = Field(max_length=100)
    password: str
    workspace_name: str = Field("", max_length=100)
    invite: str | None = None
    locale: str = "zh"
    tz_offset: int = 0


@router.post("/auth/register")
def register(body: Register, request: Request, response: Response):
    email, name = body.email.strip().lower(), body.name.strip()
    if not EMAIL.match(email):
        raise bad("invalid_email")
    if not name:
        raise bad("name_required")
    _password(body.password)
    ip_key = f"reg:{security.client_ip(request)}"
    with read_session() as db:
        limit = settings.get(db, "signup_hourly_max") or 1 << 30
        security.throttle_check(db, ip_key, limit)
    pw = security.hash_password(body.password)
    with write_session() as db:
        first = db.scalar(select(User.id).limit(1)) is None
        invite = valid_invite(db, body.invite, lock=True) if body.invite else None
        if not first and not invite and not settings.get(db, "allow_signup"):
            raise ApiError(403, "signup_closed")
        security.throttle_check(db, ip_key, limit)
        security.throttle_hit(db, ip_key, 3600_000)
        if db.scalar(select(User.id).where(User.email == email)):
            raise ApiError(409, "email_taken")
        u, ws_id = create_user(db, email, name, pw, invite=invite, workspace=body.workspace_name, locale=body.locale, tz_offset=body.tz_offset, first=first)
        security.create_session(db, u, request, response)
        return {"user": me(u), "workspace_id": ws_id}


class Login(BaseModel):
    email: str
    password: str
    code: str | None = None


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response):
    email = body.email.strip().lower()
    keys = (f"login:{email}", f"login-ip:{security.client_ip(request)}")
    with read_session() as db:  # 核对密码很慢，放在写事务外面，免得登录时挡住别人保存
        limit = settings.get(db, "login_max_attempts")
        security.throttle_check(db, keys[0], limit)
        security.throttle_check(db, keys[1], limit * 5)
        hashed = db.scalar(select(User.password_hash).where(User.email == email))
    ok = security.verify_password(hashed, body.password)
    with write_session() as db:
        u = db.scalars(select(User).where(User.email == email)).first()
        ok = ok and u is not None and u.password_hash == hashed
        failure = None
        if not ok or u.disabled_at:
            failure = ApiError(401, "bad_credentials")
        elif u.totp_secret:
            if not body.code:
                return {"totp_required": True}
            step = security.totp_verify(u.totp_secret, body.code, u.totp_last_step)
            if step is None:
                failure = ApiError(401, "bad_totp")
            else:
                u.totp_last_step = step
        if failure is None:
            for k in keys:
                security.throttle_clear(db, k)
            security.create_session(db, u, request, response)
            return {"user": me(u)}
        for k in keys:  # 失败计数要提交，所以在事务内记录、事务外抛出
            security.throttle_hit(db, k, Q15)
    raise failure


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(security.COOKIE)
    if token:
        with write_session() as db:
            uid = db.scalar(select(UserSession.user_id).where(UserSession.id == security.sha(token)))
            if uid:
                db.execute(delete(UserSession).where(UserSession.id == security.sha(token)))
                security.session_changed(db, uid)
    response.delete_cookie(security.COOKIE, path="/")
    return {"ok": True}


class MePatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    avatar: str | None = Field(None, max_length=500)
    settings: dict | None = None


@router.patch("/me")
def update_me(body: MePatch, user: CurUser):
    with write_session() as db:
        u = db.get(User, user.id)
        if body.name is not None and body.name.strip():
            u.name = body.name.strip()
        if "avatar" in body.model_fields_set:
            u.avatar = body.avatar or None
        if body.settings is not None:
            merged = {**(u.settings or {}), **body.settings}
            u.settings = {k: v for k, v in merged.items() if v is not None}
            if len(str(u.settings)) > 60_000:
                raise bad("too_large")
        return me(u)


class PasswordChange(BaseModel):
    current: str = ""
    new: str


@router.post("/me/password")
def change_password(body: PasswordChange, user: CurUser, request: Request):
    confirm(user, request, body.current)
    hashed = security.hash_password(_password(body.new))
    with write_session() as db:
        db.get(User, user.id).password_hash = hashed
        security.revoke_sessions(db, user.id, keep=request.state.session_id)
    return {"ok": True}


@router.get("/me/sessions")
def sessions(db: Db, user: CurUser, request: Request):
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at > now()).order_by(UserSession.last_seen_at.desc()))
    return [{"key": s.id[:16], "user_agent": s.user_agent, "ip": s.ip, "created_at": s.created_at, "last_seen_at": s.last_seen_at, "current": s.id == request.state.session_id} for s in rows]


@router.delete("/me/sessions/{key}")
def revoke_session(key: str, user: CurUser, request: Request):
    with write_session() as db:
        if key == "others":
            security.revoke_sessions(db, user.id, keep=request.state.session_id)
        else:
            db.execute(delete(UserSession).where(UserSession.user_id == user.id, func.substr(UserSession.id, 1, 16) == key))
            security.session_changed(db, user.id)
    return {"ok": True}


@router.post("/me/totp/setup")
def totp_setup(user: CurUser):
    secret = security.totp_new_secret()
    from urllib.parse import quote
    return {"secret": secret, "uri": f"otpauth://totp/{quote('Gotion:' + user.email)}?secret={secret}&issuer=Gotion"}


class TotpEnable(BaseModel):
    secret: str = Field(max_length=64)
    code: str


@router.post("/me/totp/enable")
def totp_enable(body: TotpEnable, user: CurUser):
    try:
        step = security.totp_verify(body.secret, body.code, None)
    except ValueError as e:
        raise bad("bad_totp") from e
    if step is None:
        raise bad("bad_totp")
    with write_session() as db:
        u = db.get(User, user.id)
        u.totp_secret, u.totp_last_step = body.secret, step
        return me(u)


class PasswordOnly(BaseModel):
    password: str = ""


@router.post("/me/totp/disable")
def totp_disable(body: PasswordOnly, user: CurUser, request: Request):
    confirm(user, request, body.password)
    with write_session() as db:
        u = db.get(User, user.id)
        u.totp_secret = u.totp_last_step = None
        return me(u)


class ResetBody(BaseModel):
    token: str
    password: str


@router.post("/auth/reset")
def reset_password(body: ResetBody):
    """凭管理员生成的一次性链接重设密码（自托管环境不依赖邮件服务）。
    丢了验证器或账号被盗的人都走这里，所以一并关掉两步验证、删掉通行密钥。"""
    def find(db):
        r = db.get(PasswordReset, security.sha(body.token))
        if r is None or r.expires_at < now():
            raise bad("invalid_token")
        return r
    with read_session() as db:
        find(db)  # 先认令牌，再做很费内存的哈希
    hashed = security.hash_password(_password(body.password))
    with write_session() as db:
        r = find(db)
        u = db.get(User, r.user_id)
        u.password_hash, u.totp_secret, u.totp_last_step = hashed, None, None
        db.execute(delete(Passkey).where(Passkey.user_id == r.user_id))
        security.revoke_sessions(db, r.user_id)
        db.delete(r)
    return {"ok": True}


# ── 邀请 ─────────────────────────────────────────────────
def valid_invite(db, token: str, lock: bool = False) -> Invite:
    q = select(Invite).where(Invite.token == token)
    inv = db.scalars(q.with_for_update() if lock else q).first()  # 加锁：限定次数的邀请不会被同时用超
    if inv is None or inv.expires_at < now() or (inv.max_uses and inv.uses >= inv.max_uses):
        raise bad("invalid_invite")
    by = db.get(Member, (inv.workspace_id, inv.created_by))  # 发邀请的人已经离开或降级：链接跟着失效
    if by is None or by.role not in (("owner", "admin", "member") if inv.page_id and inv.role == "guest" else ("owner", "admin")):
        raise bad("invalid_invite")
    return inv


def accept_invite(db, inv: Invite, user: User) -> str:
    if inv.email and inv.email != user.email:
        raise ApiError(403, "invite_email_mismatch")
    m = db.get(Member, (inv.workspace_id, user.id))
    if m is None:
        db.add(Member(workspace_id=inv.workspace_id, user_id=user.id, role=inv.role, created_at=now()))
        inv.uses += 1
        audit.log(db, inv.workspace_id, user.id, "member.join", role=inv.role, user=inv.created_by)
        db.flush()
        if inv.role != "guest":
            from .workspaces import join_defaults
            join_defaults(db, inv.workspace_id, user.id)
    p = db.get(Page, inv.page_id) if inv.page_id else None
    # 授权以发邀请的人为准：页面得在这个工作区里，而且邀请人现在仍有完全权限
    if p and p.workspace_id == inv.workspace_id and Access(db, inv.created_by).role(p.id) >= FULL:
        from .pages import grant
        grant(db, inv.page_id, f"user:{user.id}", inv.page_role or "view", inv.created_by)
    from .. import events
    events.emit(db, f"ws:{inv.workspace_id}", {"type": "members"})
    return inv.workspace_id


@router.get("/invites/{token}")
def invite_info(token: str, db: Db, user: OptUser):
    inv = valid_invite(db, token)
    w = db.get(Workspace, inv.workspace_id)
    by = db.get(User, inv.created_by)
    return {"workspace": {"id": w.id, "name": w.name, "icon": w.icon}, "invited_by": by.name if by else "", "role": inv.role, "email": inv.email,
            "already_member": bool(user and db.get(Member, (w.id, user.id)))}


@router.post("/invites/{token}/accept")
def invite_accept(token: str, user: CurUser):
    with write_session() as db:
        return {"workspace_id": accept_invite(db, valid_invite(db, token, lock=True), db.get(User, user.id))}
