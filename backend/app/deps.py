"""FastAPI 依赖：当前用户、写事务、工作区校验。"""
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import security
from .db import get_db
from .errors import ApiError
from .models import User

Db = Annotated[Session, Depends(get_db)]


def optional_user(request: Request, db: Db) -> User | None:
    hit = security.user_from_token(db, request.cookies.get(security.COOKIE))
    db.commit()  # 立刻归还连接：接口可能还要排队等线程，攥着连接去排队，人一多就互相等死
    if hit:
        request.state.session_id = hit[1].id
        return hit[0]
    return None


async def require_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise ApiError(401, "unauthorized")
    return user


async def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if not user.is_admin:
        raise ApiError(403, "forbidden", "admin only")
    return user


async def client_id(request: Request) -> str | None:
    return (request.headers.get("x-client-id") or "")[:64] or None


OptUser = Annotated[User | None, Depends(optional_user)]
CurUser = Annotated[User, Depends(require_user)]
Admin = Annotated[User, Depends(require_admin)]
ClientId = Annotated[str | None, Depends(client_id)]
