"""日历订阅（iCalendar）：手机、Google、Outlook 等日历定时来取，数据库里的日期就出现在那边。"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .. import settings
from ..db import write_session
from ..deps import CurUser, Db
from ..errors import bad, not_found
from ..models import CalendarFeed, DbProperty, Page, User
from ..perms import EDIT, VIEW, Access
from ..render import parse_when
from ..sources import Merged
from ..util import now

router = APIRouter(prefix="/api")
MAX_EVENTS = 5000  # 再多，日历应用自己也会拒收；超过时留日期靠后的，将来的安排比过去的要紧
UNTITLED = {"zh": "未命名", "ja": "無題"}


def _prop(db, did: str, prop_id: str) -> DbProperty | None:
    p = db.get(DbProperty, (did, prop_id))
    return p if p and p.type == "date" and p.deleted_at is None else None


def _mine(user_id: str, did: str, prop_id: str):
    return select(CalendarFeed).where(CalendarFeed.user_id == user_id, CalendarFeed.database_id == did, CalendarFeed.prop_id == prop_id)


@router.get("/databases/{did}/calendar/{prop_id}")
def feed_get(did: str, prop_id: str, db: Db, user: CurUser):
    Access(db, user.id).require_live(did)
    f = db.scalars(_mine(user.id, did, prop_id)).first()
    return {"token": f.token if f else None, "last_used_at": f.last_used_at if f else None}


@router.post("/databases/{did}/calendar/{prop_id}")
def feed_create(did: str, prop_id: str, user: CurUser):
    try:
        with write_session() as db:
            a = Access(db, user.id)
            a.require_live(did)
            if _prop(db, did, prop_id) is None or prop_id in a.hidden(did):
                raise bad("invalid_value", "date property")
            f = db.scalars(_mine(user.id, did, prop_id)).first()
            if f is None:
                f = CalendarFeed(token=secrets.token_urlsafe(32), user_id=user.id, database_id=did, prop_id=prop_id, created_at=now())
                db.add(f)
                db.flush()
            return {"token": f.token, "last_used_at": f.last_used_at}
    except IntegrityError:  # 两个窗口同时点：用先建好的那个
        with write_session() as db:
            return {"token": db.scalars(_mine(user.id, did, prop_id)).one().token, "last_used_at": None}


@router.delete("/databases/{did}/calendar/{prop_id}")
def feed_delete(did: str, prop_id: str, user: CurUser):
    """只认本人，不再查页面权限：已经看不到这个库的人也要能停用自己的网址。"""
    with write_session() as db:
        for f in db.scalars(_mine(user.id, did, prop_id)):
            db.delete(f)
    return {"ok": True}


def _text(s: str) -> str:
    s = "".join(c for c in s.replace("\r\n", "\n").replace("\r", "\n") if c >= " " or c == "\n")
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """规范要求每行不超过 75 字节，续行以空格开头；不能把一个字从中间切开。"""
    out, n = [], 0
    for c in line:
        w = len(c.encode("utf-8", "replace"))
        if n + w > 74:
            out.append("\r\n ")
            n = 1
        out.append(c)
        n += w
    return "".join(out)


def _span(start: str, end: str | None) -> list[str] | None:
    a, b = parse_when(start), parse_when(end)
    if a is None:
        return None
    if not a[1]:  # 全天：结束日期在规范里是「不含」的，要多加一天
        last = max(b[0].date(), a[0].date()) if b else a[0].date()
        return [f"DTSTART;VALUE=DATE:{a[0]:%Y%m%d}", f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}"]
    f = "%Y%m%dT%H%M%SZ"
    out = [f"DTSTART:{a[0].astimezone(timezone.utc):{f}}"]
    if b and b[1] and b[0] > a[0]:
        out.append(f"DTEND:{b[0].astimezone(timezone.utc):{f}}")
    return out


@router.get("/calendar/{token}.ics", include_in_schema=False)
def calendar(token: str, request: Request, db: Db):
    f = db.get(CalendarFeed, token)
    u = db.get(User, f.user_id) if f else None
    if u is None or u.disabled_at:
        raise not_found()
    did, a = f.database_id, Access(db, u.id)
    prop = _prop(db, did, f.prop_id)
    if prop is None or a.role(did) < VIEW or a.trashed(did) or prop.id in a.hidden(did):
        raise not_found()
    since = (datetime.now(timezone.utc) - timedelta(days=settings.get(db, "calendar_past_days"))).strftime("%Y-%m-%d")
    rows, hidden = [], set()
    # 合集：合并进来的表里，对应的那一列也算
    for src, col in [(did, prop.id), *((t[0], t[1][prop.id].id) for t in Merged(db, a, did).tables if prop.id in t[1])]:
        start, end = (Page.props[(col, k)].as_string() for k in ("start", "end"))
        got = db.execute(select(Page.id, Page.title, Page.updated_at, Page.inherit, start, end)
                         .where(Page.db_id == src, Page.trashed_at.is_(None), Page.archived_at.is_(None), Page.is_template.is_(False), func.coalesce(end, start) >= since)
                         .order_by(start.desc(), Page.id).limit(MAX_EVENTS)).all()
        guard = a.guarded(src) and a.role(src) < EDIT
        check = [r[0] for r in got if guard or r[3] is False]
        a.preload(check)
        hidden |= {i for i in check if a.role(i) < VIEW}
        rows += got
    rows = sorted(rows, key=lambda r: r[4], reverse=True)[:MAX_EVENTS]
    blank = UNTITLED.get((u.settings or {}).get("locale", "zh"), "Untitled")
    base, name = str(request.base_url), db.get(Page, did).title or blank
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Gotion//Calendar//ZH", "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_text(name)}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for pid, title, at, _, s, e in rows:
        span = None if pid in hidden else _span(s, e)
        if span:
            out += ["BEGIN:VEVENT", f"UID:{pid}@gotion", f"DTSTAMP:{datetime.fromtimestamp(at / 1000, timezone.utc):%Y%m%dT%H%M%SZ}", *span, f"SUMMARY:{_text(title or blank)}", f"URL:{base}p/{pid}", "END:VEVENT"]
    out.append("END:VCALENDAR")
    if now() - (f.last_used_at or 0) > 3600_000:
        db.commit()
        with write_session() as w:
            if mine := w.get(CalendarFeed, token):
                mine.last_used_at = now()
    return Response("".join(_fold(x) + "\r\n" for x in out), media_type="text/calendar; charset=utf-8", headers={"Content-Disposition": 'inline; filename="gotion.ics"'})
