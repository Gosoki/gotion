"""密码以外的登录方式：通行密钥（WebAuthn）与单点登录（OIDC）。"""
import json
import re
import secrets
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from webauthn import generate_authentication_options, generate_registration_options, options_to_json, verify_authentication_response, verify_registration_response
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement

from .. import oidc, security, settings
from ..db import read_session, write_session
from ..deps import CurUser, Db, OptUser
from ..errors import ApiError, bad, not_found
from ..models import Identity, Passkey, User
from ..util import now
from .auth import Q15, PasswordOnly, confirm, create_user, me, valid_invite

router = APIRouter(prefix="/api")
OIDC_COOKIE = "gotion_oidc"
VERIFY = UserVerificationRequirement.REQUIRED  # 必须验指纹、面容或 PIN：等于自带第二步，所以不再要求两步验证码


# ── 通行密钥 ─────────────────────────────────────────────
def _site(request: Request) -> tuple[str, str]:
    """(域名, 完整来源)。浏览器会把真实来源签进结果里，仿冒网站转发过来的过不了校验。"""
    origin = request.headers.get("origin", "")
    u = urlsplit(origin)
    if not u.hostname or u.netloc != request.headers.get("host"):
        raise bad("passkey_failed", "origin")
    return u.hostname, origin


def _key(credential: bytes) -> str:
    return security.sha(bytes_to_base64url(credential))


def _json(p: Passkey) -> dict:
    return {"id": p.id, "name": p.name, "created_at": p.created_at, "last_used_at": p.last_used_at}


@router.get("/me/passkeys")
def passkeys(db: Db, user: CurUser):
    return [_json(p) for p in db.scalars(select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.created_at))]


@router.post("/me/passkeys/options")
def passkey_options(body: PasswordOnly, user: CurUser, request: Request):
    confirm(user, request, body.password)
    host, _ = _site(request)
    with write_session() as db:
        have = [PublicKeyCredentialDescriptor(id=c) for c in db.scalars(select(Passkey.credential).where(Passkey.user_id == user.id))]
        o = generate_registration_options(rp_id=host, rp_name="Gotion", user_id=user.id.encode(), user_name=user.email, user_display_name=user.name, exclude_credentials=have,
                                          authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.REQUIRED, user_verification=VERIFY))
        return {"flow": security.flow_begin(db, "passkey-add", user=user.id, challenge=bytes_to_base64url(o.challenge)), "options": json.loads(options_to_json(o))}


class PasskeyAdd(BaseModel):
    flow: str
    credential: dict
    name: str = Field("", max_length=100)


@router.post("/me/passkeys")
def passkey_add(body: PasskeyAdd, user: CurUser, request: Request):
    host, origin = _site(request)
    with write_session() as db:
        f = security.flow_take(db, "passkey-add", body.flow)
    if f is None or f["user"] != user.id:
        raise bad("passkey_failed", "expired")
    try:
        v = verify_registration_response(credential=body.credential, expected_challenge=base64url_to_bytes(f["challenge"]), expected_rp_id=host, expected_origin=origin, require_user_verification=True)
    except (WebAuthnException, ValueError, KeyError, TypeError) as e:
        raise bad("passkey_failed", str(e)[:300]) from e
    with write_session() as db:
        if db.get(Passkey, _key(v.credential_id)):
            raise bad("passkey_failed", "duplicate")
        p = Passkey(id=_key(v.credential_id), user_id=user.id, credential=v.credential_id, public_key=v.credential_public_key, sign_count=v.sign_count, name=body.name.strip() or "Passkey", created_at=now())
        db.add(p)
        return _json(p)


@router.delete("/me/passkeys/{pid}")
def passkey_delete(pid: str, user: CurUser):
    with write_session() as db:
        p = db.get(Passkey, pid)
        if p is None or p.user_id != user.id:
            raise not_found("passkey")
        _keep_one_way_in(db, user, drop_passkey=pid)
        db.delete(p)
    return {"ok": True}


def _keep_one_way_in(db, user: User, *, drop_passkey: str = "", drop_identity: str = "") -> None:
    """没有密码的账号，至少要留一种能登录的方式。"""
    u = db.get(User, user.id)
    if not u.password_hash and not db.scalar(select(Passkey.id).where(Passkey.user_id == u.id, Passkey.id != drop_passkey).limit(1)) \
            and not (oidc.enabled(db) and db.scalar(select(Identity.id).where(Identity.user_id == u.id, Identity.id != drop_identity).limit(1))):
        raise bad("last_login_method")


@router.post("/auth/passkey/options")
def login_options(request: Request):
    host, _ = _site(request)
    ip = f"pk-opt:{security.client_ip(request)}"
    with write_session() as db:
        security.throttle_check(db, ip, 300)  # 没登录就能写库，限一下量
        security.throttle_hit(db, ip, Q15)
        o = generate_authentication_options(rp_id=host, user_verification=VERIFY)
        return {"flow": security.flow_begin(db, "passkey-login", challenge=bytes_to_base64url(o.challenge)), "options": json.loads(options_to_json(o))}


class PasskeyLogin(BaseModel):
    flow: str
    credential: dict


@router.post("/auth/passkey")
def passkey_login(body: PasskeyLogin, request: Request, response: Response):
    host, origin = _site(request)
    key = f"login-ip:{security.client_ip(request)}"
    with write_session() as db:
        security.throttle_check(db, key, settings.get(db, "login_max_attempts") * 5)
        f = security.flow_take(db, "passkey-login", body.flow)
    if f is None:
        raise bad("passkey_failed", "expired")
    try:
        with write_session() as db:
            raw = base64url_to_bytes(str(body.credential.get("rawId") or ""))
            p = db.get(Passkey, _key(raw))
            u = db.get(User, p.user_id) if p else None
            if u is None or u.disabled_at:
                raise ApiError(401, "passkey_unknown")
            v = verify_authentication_response(credential=body.credential, expected_challenge=base64url_to_bytes(f["challenge"]), expected_rp_id=host, expected_origin=origin,
                                               credential_public_key=p.public_key, credential_current_sign_count=p.sign_count, require_user_verification=True)
            p.sign_count, p.last_used_at = v.new_sign_count, now()
            security.create_session(db, u, request, response)
            return {"user": me(u)}
    except (WebAuthnException, ValueError, KeyError, TypeError) as e:
        failure = ApiError(401, "passkey_failed", str(e)[:300])
    except ApiError as e:
        failure = e
    with write_session() as db:
        security.throttle_hit(db, key, Q15)
    raise failure


# ── 单点登录 ─────────────────────────────────────────────
def _local(path: str) -> str:
    """只允许跳回本站。"""
    return path if path.startswith("/") and not path.startswith("//") and not re.search(r"[\x00-\x20\\\x7f]", path) else "/"  # 浏览器会忽略制表符和换行：/<TAB>/x 等于 //x


def _begin(request: Request, response: Response, **data) -> str:
    with read_session() as db:
        if not oidc.enabled(db):
            raise ApiError(403, "oidc_off")
        c = oidc.config(db)
    state = secrets.token_urlsafe(24)
    url, keep = oidc.start(c, f"{str(request.base_url).rstrip('/')}/api/auth/oidc/callback", state)
    with write_session() as db:
        token = security.flow_begin(db, "oidc", state=state, issuer=c["issuer"], **keep, **data)
    # 登录要在同一个浏览器里走完，别人发来的回调链接不认
    response.set_cookie(OIDC_COOKIE, token, max_age=security.FLOW // 1000, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/api/auth/oidc")
    return url


def _fail(e: ApiError, linking: bool) -> str:
    return f"/{'?settings=account&' if linking else 'login?'}sso_error={quote(e.code)}&detail={quote(e.detail)}"


@router.get("/auth/oidc/start", include_in_schema=False)
def oidc_start(request: Request, next: str = "/", invite: str = "", locale: str = "zh", tz: int = 0):
    out = RedirectResponse("/", 303)
    try:
        out.headers["location"] = _begin(request, out, link=None, next=_local(next)[:500], invite=invite[:64], locale=locale[:5], tz=tz)
    except ApiError as e:
        out.headers["location"] = _fail(e, False)
    return out


@router.post("/me/identities")
def oidc_link(body: PasswordOnly, user: CurUser, request: Request, response: Response):
    """把已有账号和单点登录绑在一起。"""
    confirm(user, request, body.password)
    return {"url": _begin(request, response, link=user.id)}


@router.get("/me/identities")
def identities(db: Db, user: CurUser):
    return [{"id": i.id, "issuer": i.issuer, "email": i.email, "created_at": i.created_at} for i in db.scalars(select(Identity).where(Identity.user_id == user.id))]


@router.delete("/me/identities/{iid}")
def oidc_unlink(iid: str, user: CurUser):
    with write_session() as db:
        i = db.get(Identity, iid)
        if i is None or i.user_id != user.id:
            raise not_found("identity")
        _keep_one_way_in(db, user, drop_identity=iid)
        db.delete(i)
    return {"ok": True}


@router.get("/auth/oidc/callback", include_in_schema=False)
def oidc_callback(request: Request, user: OptUser, code: str = "", state: str = "", error: str = "", error_description: str = ""):
    out = RedirectResponse("/", 303)
    out.delete_cookie(OIDC_COOKIE, path="/api/auth/oidc")
    with write_session() as db:
        f = security.flow_take(db, "oidc", request.cookies.get(OIDC_COOKIE, ""))
        c = oidc.config(db)
    linking = bool(f and f["link"])
    try:
        if f is None or not secrets.compare_digest(f["state"], state) or f["issuer"] != c["issuer"]:
            raise bad("oidc_expired")
        if error or not code:
            raise bad("oidc_failed", (error_description or error)[:300])
        who = oidc.finish(c, code, f)
        with write_session() as db:
            out.headers["location"] = _enter(db, c, who, f, user, request, out)
    except ApiError as e:
        out.headers["location"] = _fail(e, linking)
    return out


def _enter(db, c: dict, who: dict, f: dict, user: User | None, request: Request, out: Response) -> str:
    iid = security.sha(f"{c['issuer'].rstrip('/')}\n{who['sub']}")
    known = db.get(Identity, iid)

    def link(uid: str) -> None:
        db.add(Identity(id=iid, user_id=uid, issuer=c["issuer"], email=who["email"] or None, created_at=now()))
    if f["link"]:
        if user is None or user.id != f["link"]:
            raise bad("oidc_expired")
        if known and known.user_id != user.id:
            raise bad("oidc_taken")
        if known is None:
            link(user.id)
        return "/?settings=account"
    to = f["next"]
    if known:
        u = db.get(User, known.user_id)
        if f["invite"]:
            to = f"/invite/{quote(f['invite'])}"
    else:
        if not who["email"] or not who["verified"]:
            raise bad("oidc_email_unverified")
        if db.scalar(select(User.id).where(User.email == who["email"])):
            # 注册时不验证邮箱，同名账号可能是别人抢先建的，所以不自动合并，由本人登录后绑定
            raise bad("oidc_link_required")
        if db.scalar(select(User.id).limit(1)) is None:
            raise bad("oidc_no_admin")
        invite = valid_invite(db, f["invite"], lock=True) if f["invite"] else None
        if not invite and not c["signup"] and not settings.get(db, "allow_signup"):
            raise ApiError(403, "signup_closed")
        u, _ = create_user(db, who["email"], who["name"] or who["email"], "", invite=invite, locale=f["locale"], tz_offset=f["tz"])
        db.flush()
        link(u.id)
    if u.disabled_at:
        raise ApiError(401, "bad_credentials")
    security.create_session(db, u, request, out)
    return to
