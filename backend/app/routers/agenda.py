"""总日历：把散在各张表里的日期放到一起看。"""
import re
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import ics, net, serialize, settings
from ..db import read_session, write_session
from ..deps import CurUser, Db
from ..errors import ApiError, bad, not_found
from ..models import CalendarSource, DbProperty, Page
from ..perms import EDIT, ROLE_NAMES, VIEW, Access
from ..util import fast, new_id, now

router = APIRouter(prefix="/api")
MAX_DAYS, MAX_ROWS, MAX_BYTES = 100, 5000, 10_000_000
Color = Literal["gray", "brown", "orange", "yellow", "green", "blue", "purple", "pink", "red"]


def window(start: str, end: str) -> tuple[date, date]:
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise bad("invalid_value", "date")
    if not 0 <= (b - a).days <= MAX_DAYS:
        raise bad("invalid_value", "range")
    return a, b


@router.get("/workspaces/{ws_id}/calendar")
def agenda(ws_id: str, start: str, end: str, db: Db, user: CurUser):
    """start、end 是首尾两天（都算在内）。时刻按 UTC 存，前后各多取一天，由前端按当地时间裁掉。"""
    lo, hi = window(start, end)
    a = Access(db, user.id)
    a.require_member(ws_id)
    cols: dict[str, list[DbProperty]] = {}
    for p in db.scalars(select(DbProperty).join(Page, Page.id == DbProperty.database_id)
                        .where(Page.workspace_id == ws_id, Page.trashed_at.is_(None), DbProperty.type.in_(("date", "status")), DbProperty.deleted_at.is_(None)).order_by(DbProperty.position, DbProperty.id)):
        cols.setdefault(p.database_id, []).append(p)
    a.preload(cols)
    cols = {d: [p for p in ps if p.id not in a.hidden(d)] for d, ps in cols.items() if a.role(d) >= VIEW and not a.trashed(d) and not a.archived(d)}
    cols = {d: ps for d, ps in cols.items() if any(p.type == "date" for p in ps)}
    since, until = (lo - timedelta(days=1)).isoformat(), (hi + timedelta(days=2)).isoformat()
    rows, roles, left = [], {}, MAX_ROWS
    for d, ps in cols.items():
        hit = []
        for p in ps:
            if p.type == "date":
                s, e = (Page.props[(p.id, k)].as_string() for k in ("start", "end"))
                hit.append((func.coalesce(e, s) >= since) & (s < until))
        got = a.mask(serialize.pages_where(db, Page.db_id == d, Page.trashed_at.is_(None), Page.archived_at.is_(None), Page.is_template.is_(False), or_(*hit), order=Page.id, limit=left)) if left else []
        left -= len(got)
        guard = a.guarded(d) and a.role(d) < EDIT
        check = [r["id"] for r in got if guard or r.get("inherit") is False]
        a.preload(check)
        hidden = {i for i in check if a.role(i) < VIEW}
        got = [r for r in got if r["id"] not in hidden]
        if guard:
            roles |= {r["id"]: ROLE_NAMES[a.role(r["id"])] for r in got}
        rows += got
    names = {i: (t, icon) for i, t, icon in db.execute(select(Page.id, Page.title, Page.icon).where(Page.id.in_(cols)))} if cols else {}
    tables = [{"id": d, "title": names[d][0], "icon": names[d][1], "props": [serialize.prop(p) for p in ps]} for d, ps in cols.items() if d in names]
    return fast({"rows": rows, "roles": roles, "tables": sorted(tables, key=lambda t: t["title"] or ""), "full": not left})


# ── 别处的日历 ───────────────────────────────────────────
_cache: OrderedDict[str, tuple[float, int, tuple]] = OrderedDict()  # 网址 → (取到的时间, 大约占多少内存, 解析结果)
CACHE_BYTES = 200_000_000
_lock = threading.Lock()


def _load(url: str, private: bool, ttl: float) -> tuple[str, list[dict], dict]:
    with _lock:
        hit = _cache.get(url)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[2]
    try:
        _, _, body, status = net.fetch("GET", url, allow_private=private, max_bytes=MAX_BYTES, headers={"Accept": "text/calendar,*/*;q=0.5"})
        raw = body.decode("utf-8", "replace")
        if status >= 400 or "BEGIN:VCALENDAR" not in raw[:2000]:
            raise bad("not_a_calendar")
        got = ics.parse(raw)
    except ApiError:
        if hit:  # 对方一时连不上：先用上次取到的，过一分钟再试
            with _lock:
                _cache[url] = (time.monotonic() - ttl + 60, *hit[1:])
            return hit[2]
        raise
    with _lock:
        # 解析后比原文大得多：每条日程约 1 KB，每个例外日期约 300 字节
        _cache[url] = (time.monotonic(), len(raw) + sum(1000 + 300 * (len(e["EXDATE"]) + len(e["RDATE"])) for e in got[1]), got)
        _cache.move_to_end(url)
        size = sum(x[1] for x in _cache.values())
        while size > CACHE_BYTES and len(_cache) > 1:
            size -= _cache.popitem(last=False)[1][1]
    return got


class Source(BaseModel):
    url: str = Field(max_length=2000)
    name: str = Field("", max_length=200)
    color: Color = "gray"


class SourcePatch(BaseModel):
    name: str | None = Field(None, max_length=200)
    color: Color | None = None


def _rules(db) -> tuple[bool, float]:
    return settings.get(db, "webhook_allow_private"), settings.get(db, "calendar_refresh_min") * 60


def _mine(db, sid: str, user_id: str) -> CalendarSource:
    s = db.get(CalendarSource, sid)
    if s is None or s.user_id != user_id:
        raise not_found()
    return s


def _out(s: CalendarSource) -> dict:
    return {"id": s.id, "name": s.name, "url": s.url, "color": s.color}


@router.get("/calendar-sources")
def sources(db: Db, user: CurUser):
    return [_out(s) for s in db.scalars(select(CalendarSource).where(CalendarSource.user_id == user.id).order_by(CalendarSource.created_at, CalendarSource.id))]


@router.post("/calendar-sources")
def source_add(body: Source, user: CurUser):
    url = re.sub(r"^webcals?://", "https://", body.url.strip(), flags=re.I)
    with read_session() as db:
        have = list(db.scalars(select(CalendarSource).where(CalendarSource.user_id == user.id)))
        if len(have) >= settings.get(db, "calendar_sources_max"):
            raise bad("too_many_calendars")
        rules = _rules(db)
    if any(s.url == url for s in have):
        raise bad("calendar_exists")
    name = _load(url, *rules)[0]  # 先取一次：网址不对当场就说
    with write_session() as db:
        s = CalendarSource(id=new_id(), user_id=user.id, url=url, name=(body.name.strip() or name or urlsplit(url).hostname or "")[:200], color=body.color, created_at=now())
        db.add(s)
        db.flush()
        return _out(s)


@router.patch("/calendar-sources/{sid}")
def source_edit(sid: str, body: SourcePatch, user: CurUser):
    with write_session() as db:
        s = _mine(db, sid, user.id)
        s.name, s.color = (body.name or "").strip() or s.name, body.color or s.color
        return _out(s)


@router.delete("/calendar-sources/{sid}")
def source_delete(sid: str, user: CurUser):
    with write_session() as db:
        db.delete(_mine(db, sid, user.id))
    return {"ok": True}


@router.get("/calendar-sources/{sid}/events")
def source_events(sid: str, start: str, end: str, db: Db, user: CurUser, tz: str = "UTC"):
    lo, hi = window(start, end)
    url, rules = _mine(db, sid, user.id).url, _rules(db)
    db.rollback()  # 对方可能很慢，等的时候不占着数据库连接
    _, events, zones = _load(url, *rules)
    items, full = ics.expand([dict(e) for e in events], zones, lo, hi, ics.zone(tz, timezone.utc))
    return fast({"events": items, "full": full})
