"""读 iCalendar：把一份日历里落在某段时间内的日程摊开（含重复、例外和改期）。"""
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from itertools import islice
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

BUDGET = 200_000  # 所有重复规则加起来最多推算多少次，防止有人拿怪规则拖垮服务
MAX_EVENTS = 3000
# Outlook 导出的时区名不是标准写法，常见的几个对上
WINDOWS = {"Tokyo Standard Time": "Asia/Tokyo", "China Standard Time": "Asia/Shanghai", "Taipei Standard Time": "Asia/Taipei", "Korea Standard Time": "Asia/Seoul", "Singapore Standard Time": "Asia/Singapore",
           "India Standard Time": "Asia/Kolkata", "GMT Standard Time": "Europe/London", "W. Europe Standard Time": "Europe/Berlin", "Romance Standard Time": "Europe/Paris", "Eastern Standard Time": "America/New_York",
           "Central Standard Time": "America/Chicago", "Mountain Standard Time": "America/Denver", "Pacific Standard Time": "America/Los_Angeles", "AUS Eastern Standard Time": "Australia/Sydney", "UTC": "UTC"}
_ESC = re.compile(r"\\(.)", re.S)
_DUR = re.compile(r"^([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def zone(name: str | None, default: tzinfo) -> tzinfo:
    name = WINDOWS.get(name or "", name or "")
    for n in (name, "/".join(name.split("/")[-2:])):  # 有的软件写成 /mozilla.org/20050126_1/Asia/Tokyo
        try:
            return ZoneInfo(n) if n else default
        except Exception:
            pass
    return default


def _text(s: str) -> str:
    return _ESC.sub(lambda m: "\n" if m[1] in "nN" else m[1], s).strip()


def _lines(raw: str):
    for line in re.sub(r"\r?\n[ \t]", "", raw).splitlines():
        head, q = "", False
        for i, c in enumerate(line):  # 参数值里可以有带引号的冒号
            q ^= c == '"'
            if c == ":" and not q:
                head, value = line[:i], line[i + 1:]
                break
        else:
            continue
        name, *params = head.split(";")
        yield name.upper(), dict((k.upper(), v.strip('"')) for k, _, v in (p.partition("=") for p in params)), value


def _when(value: str, params: dict, tz: tzinfo) -> tuple[datetime, tzinfo | None]:
    """返回 (当地时刻，不带时区；时区)。全天的时区是 None。"""
    v = value.strip()
    if params.get("VALUE") == "DATE" or len(v) == 8:
        return datetime.strptime(v[:8], "%Y%m%d"), None
    return datetime.strptime(v[:15], "%Y%m%dT%H%M%S"), timezone.utc if v.endswith("Z") else zone(params.get("TZID"), tz)


def _span(e: dict, start: datetime, tz) -> timedelta:
    if "DTEND" in e:
        end, etz = _when(e["DTEND"][1], e["DTEND"][0], tz)
        if e["zone"] is None or etz is None:
            return max(end - start, timedelta(0))
        return max(end.replace(tzinfo=etz).astimezone(timezone.utc) - start.replace(tzinfo=e["zone"]).astimezone(timezone.utc), timedelta(0))
    if "DURATION" in e and (m := _DUR.match(e["DURATION"][1].strip())):
        w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
        return timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return timedelta(days=1) if e["zone"] is None else timedelta(0)


def parse(raw: str) -> tuple[str, list[dict]]:
    """日历名和里面的日程（还没摊开）。"""
    name, out, cur, depth = "", [], None, 0
    for key, params, value in _lines(raw):
        if key == "BEGIN":
            if value.strip().upper() == "VEVENT":
                cur, depth = {"EXDATE": [], "RDATE": []}, 0
            elif cur is not None:
                depth += 1  # 提醒等嵌在里面的，不要当成日程自己的字段
        elif key == "END":
            if value.strip().upper() == "VEVENT":
                if cur is not None and "DTSTART" in cur:
                    out.append(cur)
                cur = None
            elif cur is not None:
                depth -= 1
        elif cur is None:
            name = _text(value) if key == "X-WR-CALNAME" else name
        elif not depth:
            if key in ("EXDATE", "RDATE"):
                cur[key] += [(params, v) for v in value.split(",") if v.strip()]
            elif key not in cur:
                cur[key] = (params, value)
    return name, out


def _repeat(e: dict, start: datetime, tz, budget: list[int], hi: datetime):
    """重复规则推出来的每一次开始时刻（当地时间，不带时区）。"""
    rule = e["RRULE"][1].strip()
    if re.search(r"FREQ=(SECONDLY|MINUTELY|HOURLY)", rule, re.I) or start.year < 1900:
        return [start]
    if m := re.search(r"UNTIL=(\d{8}T\d{6})Z", rule, re.I):  # 截止时间按 UTC 给，换成和开始时刻同一种
        u = datetime.strptime(m[1], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
        rule = rule.replace(m[0], f"UNTIL={(u.astimezone(e['zone']) if e['zone'] else u):%Y%m%dT%H%M%S}")
    elif m := re.search(r"UNTIL=(\d{8})(?!T)", rule, re.I):
        rule = rule.replace(m[0], f"UNTIL={m[1]}T235959")
    try:
        it = iter(rrulestr(rule, dtstart=start))
    except (ValueError, TypeError, KeyError):
        return [start]
    out = []
    for x in islice(it, budget[0]):
        budget[0] -= 1
        if x > hi:
            break
        out.append(x)
    return out


def expand(events: list[dict], lo: date, hi: date, tz: tzinfo) -> list[dict]:
    """lo 到 hi（都算在内）之间的日程，按开始时间排序。全天的给日期，其余给 UTC 时刻。"""
    a, b, budget = datetime.combine(lo, datetime.min.time()), datetime.combine(hi, datetime.min.time()) + timedelta(days=1), [BUDGET]
    out, moved = [], set()
    ready = []
    for e in events:
        try:
            start, e["zone"] = _when(e["DTSTART"][1], e["DTSTART"][0], tz)
            length = _span(e, start, tz)
            uid = e.get("UID", ({}, ""))[1]
            if "RECURRENCE-ID" in e:
                r, rz = _when(e["RECURRENCE-ID"][1], e["RECURRENCE-ID"][0], tz)
                moved.add((uid, r.replace(tzinfo=rz).astimezone(timezone.utc).replace(tzinfo=None) if rz else r))
        except (ValueError, OverflowError):
            continue
        ready.append((e, start, length, uid))

    def utc(x: datetime, z) -> datetime:
        return x.replace(tzinfo=z).astimezone(timezone.utc).replace(tzinfo=None) if z else x

    for e, start, length, uid in ready:
        if e.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
            continue
        z, own = e["zone"], "RECURRENCE-ID" in e
        try:
            times = _repeat(e, start, tz, budget, b + timedelta(days=1)) if "RRULE" in e and not own else [start]
            skip = set()
            for p, v in e["EXDATE"]:
                x, xz = _when(v, p, tz)
                skip.add(utc(x, xz))
            for p, v in e["RDATE"]:
                x, _ = _when(v.split("/")[0], p, tz)
                times.append(x)
            for x in dict.fromkeys(times):
                u = utc(x, z)
                if u in skip or not own and (uid, u) in moved:
                    continue
                local = u.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None) if z else x
                if local >= b or local + max(length, timedelta(minutes=1)) <= a:
                    continue
                item = {"title": _text(e.get("SUMMARY", ({}, ""))[1])[:500], "start": f"{u:%Y-%m-%dT%H:%M:%SZ}" if z else f"{x:%Y-%m-%d}"}
                if z and length:
                    item["end"] = f"{u + length:%Y-%m-%dT%H:%M:%SZ}"
                elif not z and length > timedelta(days=1):  # 规范里结束那天不算在内
                    item["end"] = f"{x + length - timedelta(days=1):%Y-%m-%d}"
                for k, name, n in (("LOCATION", "place", 300), ("DESCRIPTION", "note", 2000), ("URL", "url", 1000)):
                    if e.get(k) and (t := _text(e[k][1])[:n]):
                        item[name] = t
                if not str(item.get("url", "http")).startswith("http"):
                    del item["url"]
                out.append(item)
        except (ValueError, OverflowError):
            continue
        if len(out) >= MAX_EVENTS:
            break
    return sorted(out[:MAX_EVENTS], key=lambda i: i["start"])
