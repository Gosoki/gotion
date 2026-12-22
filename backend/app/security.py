"""密码、会话、限流、两步验证。"""
import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request, Response
from sqlalchemy import case, delete, select
from sqlalchemy.dialects import postgresql, sqlite

from . import config, events, settings
from .errors import ApiError
from .models import AuthFlow, PasswordReset, Throttle, User, UserSession
from .util import now

COOKIE = "gotion_session"
_ph = PasswordHasher()
_DUMMY = _ph.hash("gotion-dummy-password")
_gate = threading.BoundedSemaphore(4)  # 每次哈希要占 64MB 内存，限制同时进行的个数
DAY = 86_400_000
FRESH, FLOW = 15 * 60_000, 10 * 60_000  # 「刚登录」的时限；登录流程要在多久内走完


def hash_password(pw: str) -> str:
    with _gate:
        return _ph.hash(pw)


def verify_password(hashed: str | None, pw: str) -> bool:
    """账号不存在时也跑一次哈希，避免用响应时间枚举邮箱。"""
    try:
        with _gate:
            return _ph.verify(hashed or _DUMMY, pw) and bool(hashed)
    except (VerificationError, InvalidHashError):
        return False


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def create_session(db, user: User, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    ttl = settings.get(db, "session_days") * DAY
    t = now()
    db.add(UserSession(id=sha(token), user_id=user.id, created_at=t, last_seen_at=t, expires_at=t + ttl,
                       user_agent=(request.headers.get("user-agent") or "")[:400], ip=client_ip(request)))
    response.set_cookie(COOKIE, token, max_age=ttl // 1000, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")


def user_from_token(db, token: str | None) -> tuple[User, UserSession] | None:
    if not token:
        return None
    row = db.execute(select(User, UserSession).join(UserSession, UserSession.user_id == User.id)
                     .where(UserSession.id == sha(token), UserSession.expires_at > now(), User.disabled_at.is_(None))).first()
    return (row[0], row[1]) if row else None


def revoke_sessions(db, user_id: str, keep: str | None = None) -> None:
    q = delete(UserSession).where(UserSession.user_id == user_id)
    if keep:
        q = q.where(UserSession.id != keep)
    db.execute(q)
    session_changed(db, user_id)


def session_changed(db, user_id: str) -> None:
    """登录状态有变：让所有进程复核这个人的长连接，失效的立即断开。"""
    events.emit(db, f"user:{user_id}", {"type": "session"})


def new_reset(db, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    db.add(PasswordReset(id=sha(token), user_id=user_id, expires_at=now() + DAY))
    return token


def confirm(db, user: User, request: Request, password: str) -> bool:
    """改登录方式之前确认是本人：核对密码；没有密码的账号要求是刚登录的。"""
    if user.password_hash:
        return verify_password(user.password_hash, password)
    s = db.get(UserSession, request.state.session_id)
    return s is not None and now() - s.created_at < FRESH


# ── 登录流程的临时数据 ─────────────────────────────────────
def flow_begin(db, kind: str, **data) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthFlow(id=sha(token), data={"kind": kind, **data}, expires_at=now() + FLOW))
    return token


def flow_take(db, kind: str, token: str) -> dict | None:
    """取出即作废，同一份数据不能用第二次。"""
    row = db.execute(delete(AuthFlow).where(AuthFlow.id == sha(token)).returning(AuthFlow.data, AuthFlow.expires_at)).first()
    return row[0] if row and row[1] > now() and row[0]["kind"] == kind else None


# ── 限流（存库，多进程共享）────────────────────────────────
def throttle_check(db, key: str, limit: int) -> None:
    row = db.get(Throttle, key[:200])
    if row and row.reset_at > now() and row.count >= limit:
        raise ApiError(429, "too_many_attempts", retry_after=(row.reset_at - now()) // 1000)


def throttle_hit(db, key: str, window_ms: int) -> None:
    t, insert = now(), (sqlite if config.IS_SQLITE else postgresql).insert(Throttle)
    over = Throttle.reset_at <= t
    db.execute(insert.values(key=key[:200], count=1, reset_at=t + window_ms).on_conflict_do_update(
        index_elements=["key"], set_={"count": case((over, 1), else_=Throttle.count + 1), "reset_at": case((over, t + window_ms), else_=Throttle.reset_at)}))


def throttle_clear(db, key: str) -> None:
    db.execute(delete(Throttle).where(Throttle.key == key[:200]))


# ── TOTP（RFC 6238）────────────────────────────────────────
def totp_new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def _totp(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    o = digest[-1] & 0xF
    return f"{(struct.unpack('>I', digest[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_verify(secret: str, code: str, last_step: int | None) -> int | None:
    """返回命中的时间步；同一个码不能用第二次。"""
    code = (code or "").replace(" ", "")
    cur = int(time.time()) // 30
    for step in (cur - 1, cur, cur + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(_totp(secret, step), code):
            return step
    return None
