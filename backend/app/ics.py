"""读 iCalendar：把一份日历里落在某段时间内的日程摊开（含重复、例外和改期）。"""
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

from .recur import Rule, Spent

BUDGET = 1_000_000  # 所有重复规则加起来最多检查多少天，防止有人拿怪规则拖垮服务
MAX_EVENTS = 3000   # 一次最多摊开多少条
MAX_ITEMS = 100_000  # 一份日历最多收多少条（例外日期也算），超出的不收
# Outlook 的时区名不是标准写法。对照表来自 Unicode CLDR 的 windowsZones
WINDOWS = {k: v for v, ks in {
    "Etc/GMT+12": "Dateline", "Etc/GMT+11": "UTC-11", "America/Adak": "Aleutian", "Pacific/Honolulu": "Hawaiian", "Pacific/Marquesas": "Marquesas", "America/Anchorage": "Alaskan", "Etc/GMT+9": "UTC-09",
    "America/Tijuana": "Pacific|(Mexico)", "Etc/GMT+8": "UTC-08", "America/Los_Angeles": "Pacific", "America/Phoenix": "US Mountain", "America/Mazatlan": "Mountain|(Mexico)", "America/Denver": "Mountain", "America/Whitehorse": "Yukon",
    "America/Guatemala": "Central America", "America/Chicago": "Central", "Pacific/Easter": "Easter Island", "America/Mexico_City": "Central|(Mexico)", "America/Regina": "Canada Central", "America/Bogota": "SA Pacific",
    "America/Cancun": "Eastern|(Mexico)", "America/New_York": "Eastern", "America/Port-au-Prince": "Haiti", "America/Havana": "Cuba", "America/Indianapolis": "US Eastern", "America/Grand_Turk": "Turks And Caicos",
    "America/Asuncion": "Paraguay", "America/Halifax": "Atlantic", "America/Caracas": "Venezuela", "America/Cuiaba": "Central Brazilian", "America/La_Paz": "SA Western", "America/Santiago": "Pacific SA", "America/St_Johns": "Newfoundland",
    "America/Araguaina": "Tocantins", "America/Sao_Paulo": "E. South America", "America/Cayenne": "SA Eastern", "America/Buenos_Aires": "Argentina", "America/Nuuk": "Greenland", "America/Montevideo": "Montevideo", "America/Punta_Arenas": "Magallanes",
    "America/Miquelon": "Saint Pierre", "America/Bahia": "Bahia", "Etc/GMT+2": "UTC-02", "Atlantic/Azores": "Azores", "Atlantic/Cape_Verde": "Cape Verde", "Etc/UTC": "UTC|", "Europe/London": "GMT", "Atlantic/Reykjavik": "Greenwich",
    "Africa/Sao_Tome": "Sao Tome", "Africa/Casablanca": "Morocco", "Europe/Berlin": "W. Europe", "Europe/Budapest": "Central Europe", "Europe/Paris": "Romance", "Europe/Warsaw": "Central European", "Africa/Lagos": "W. Central Africa",
    "Asia/Amman": "Jordan", "Europe/Bucharest": "GTB", "Asia/Beirut": "Middle East", "Africa/Cairo": "Egypt", "Europe/Chisinau": "E. Europe", "Asia/Damascus": "Syria", "Asia/Hebron": "West Bank", "Africa/Johannesburg": "South Africa",
    "Europe/Kiev": "FLE", "Asia/Jerusalem": "Israel", "Africa/Juba": "South Sudan", "Europe/Kaliningrad": "Kaliningrad", "Africa/Khartoum": "Sudan", "Africa/Tripoli": "Libya", "Africa/Windhoek": "Namibia", "Asia/Baghdad": "Arabic",
    "Europe/Istanbul": "Turkey", "Asia/Riyadh": "Arab", "Europe/Minsk": "Belarus", "Europe/Moscow": "Russian", "Africa/Nairobi": "E. Africa", "Asia/Tehran": "Iran", "Asia/Dubai": "Arabian", "Europe/Astrakhan": "Astrakhan",
    "Asia/Baku": "Azerbaijan", "Europe/Samara": "Russia Time Zone 3|", "Indian/Mauritius": "Mauritius", "Europe/Saratov": "Saratov", "Asia/Tbilisi": "Georgian", "Europe/Volgograd": "Volgograd", "Asia/Yerevan": "Caucasus",
    "Asia/Kabul": "Afghanistan", "Asia/Tashkent": "West Asia", "Asia/Yekaterinburg": "Ekaterinburg", "Asia/Karachi": "Pakistan", "Asia/Qyzylorda": "Qyzylorda", "Asia/Kolkata": "India", "Asia/Colombo": "Sri Lanka", "Asia/Kathmandu": "Nepal",
    "Asia/Almaty": "Central Asia", "Asia/Dhaka": "Bangladesh", "Asia/Omsk": "Omsk", "Asia/Yangon": "Myanmar", "Asia/Bangkok": "SE Asia", "Asia/Barnaul": "Altai", "Asia/Hovd": "W. Mongolia", "Asia/Krasnoyarsk": "North Asia",
    "Asia/Novosibirsk": "N. Central Asia", "Asia/Tomsk": "Tomsk", "Asia/Shanghai": "China", "Asia/Irkutsk": "North Asia East", "Asia/Singapore": "Singapore", "Australia/Perth": "W. Australia", "Asia/Taipei": "Taipei", "Asia/Ulaanbaatar": "Ulaanbaatar",
    "Australia/Eucla": "Aus Central W.", "Asia/Chita": "Transbaikal", "Asia/Tokyo": "Tokyo", "Asia/Pyongyang": "North Korea", "Asia/Seoul": "Korea", "Asia/Yakutsk": "Yakutsk", "Australia/Adelaide": "Cen. Australia", "Australia/Darwin": "AUS Central",
    "Australia/Brisbane": "E. Australia", "Australia/Sydney": "AUS Eastern", "Pacific/Port_Moresby": "West Pacific", "Australia/Hobart": "Tasmania", "Asia/Vladivostok": "Vladivostok", "Australia/Lord_Howe": "Lord Howe", "Pacific/Bougainville": "Bougainville",
    "Asia/Srednekolymsk": "Russia Time Zone 10|", "Asia/Magadan": "Magadan", "Pacific/Norfolk": "Norfolk", "Asia/Sakhalin": "Sakhalin", "Pacific/Guadalcanal": "Central Pacific", "Asia/Kamchatka": "Russia Time Zone 11|", "Pacific/Auckland": "New Zealand",
    "Etc/GMT-12": "UTC+12", "Pacific/Fiji": "Fiji", "Pacific/Chatham": "Chatham Islands", "Etc/GMT-13": "UTC+13", "Pacific/Tongatapu": "Tonga", "Pacific/Apia": "Samoa", "Pacific/Kiritimati": "Line Islands",
}.items() for k in [ks[:-1] if ks.endswith("|") else ks if ks.startswith("UTC") else f"{ks.partition('|')[0]} Standard Time{' ' + ks.partition('|')[2] if '|' in ks else ''}"]}
_ESC = re.compile(r"\\(.)", re.S)
_DUR = re.compile(r"^([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
_STAMP = re.compile(r"^(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d))?")
_KEEP = {"DTSTART", "DTEND", "DURATION", "RRULE", "RECURRENCE-ID", "UID", "SUMMARY", "LOCATION", "DESCRIPTION", "URL", "STATUS"}


class FileZone(tzinfo):
    """文件里自带的时区定义（VTIMEZONE），用在名字认不出来的时候。"""

    def __init__(self, parts: list[dict]):
        self.parts, self.seen = [], {}
        for p in parts[:50]:
            try:
                sign, h, m = re.match(r"^([+-])(\d\d)(\d\d)", p["TZOFFSETTO"][1].strip()).groups()
                rule = Rule(p["RRULE"][1]) if "RRULE" in p else None
                self.parts.append((_stamp(p["DTSTART"][1]), rule, _until(p["RRULE"][1], timezone.utc) if rule else None, timedelta(hours=int(h), minutes=int(m)) * (-1 if sign == "-" else 1)))
            except (KeyError, ValueError, AttributeError):
                continue
        if not self.parts:
            raise ValueError("empty zone")

    def utcoffset(self, dt):
        x = dt.replace(tzinfo=None, fold=0)
        key = x.replace(minute=0, second=0, microsecond=0)
        if key not in self.seen:
            if len(self.seen) > 5000:
                self.seen.clear()
            best, out = None, min(self.parts, key=lambda p: p[0])[3]
            for start, rule, until, offset in self.parts:  # 离这一刻最近的一次换时制
                try:
                    at = max(rule.between(start, x - timedelta(days=800), x, until, [5000]), default=None) if rule else start if start <= x else None
                except (Spent, ValueError, OverflowError):
                    continue
                if at and (best is None or at > best):
                    best, out = at, offset
            self.seen[key] = out
        return self.seen[key]

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return None

    def fromutc(self, dt):
        x = dt + self.utcoffset(dt)
        return dt + self.utcoffset(x)


def zone(name: str | None, default: tzinfo, own: dict[str, tzinfo] | None = None) -> tzinfo:
    raw = (name or "").strip()
    if raw:
        name = WINDOWS.get(raw, raw)
        for n in (name, "/".join(name.split("/")[-2:])):  # 有的软件写成 /mozilla.org/20050126_1/Asia/Tokyo
            try:
                return ZoneInfo(n)
            except Exception:
                pass
    return (own or {}).get(raw, default)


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


def _stamp(v: str) -> datetime:
    m = _STAMP.match(v.strip())
    if not m:
        raise ValueError("date")
    y, mo, d, h, mi, s = (int(x or 0) for x in m.groups())
    return datetime(y, mo, d, h, mi, min(s, 59))  # 规范允许闰秒 60


def _when(value: str, params: dict, tz: tzinfo, own: dict) -> tuple[datetime, tzinfo | None]:
    """返回 (当地时刻，不带时区；时区)。全天的时区是 None。"""
    v = value.strip()
    if params.get("VALUE") == "DATE" or len(v) == 8:
        return _stamp(v[:8]), None
    return _stamp(v), timezone.utc if v.endswith("Z") else zone(params.get("TZID"), tz, own)


def _span(e: dict, start: datetime, tz, own: dict) -> timedelta:
    if "DTEND" in e:
        end, etz = _when(e["DTEND"][1], e["DTEND"][0], tz, own)
        if e["zone"] is None or etz is None:
            return max(end - start, timedelta(0))
        return max(end.replace(tzinfo=etz).astimezone(timezone.utc) - start.replace(tzinfo=e["zone"]).astimezone(timezone.utc), timedelta(0))
    if "DURATION" in e and (m := _DUR.match(e["DURATION"][1].strip())):
        w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
        return timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return timedelta(days=1) if e["zone"] is None else timedelta(0)


def parse(raw: str) -> tuple[str, list[dict], dict[str, tzinfo]]:
    """日历名、里面的日程（还没摊开）、文件自带的时区。"""
    name, out, cur, depth, items = "", [], None, 0, 0
    zones: dict[str, list[dict]] = {}
    zid, part = "", None
    for key, params, value in _lines(raw):
        what = value.strip().upper() if key in ("BEGIN", "END") else ""
        if key == "BEGIN":
            if what == "VEVENT":
                cur, depth = {"EXDATE": [], "RDATE": []}, 0
            elif cur is not None:
                depth += 1  # 提醒等嵌在里面的，不要当成日程自己的字段
            elif what in ("STANDARD", "DAYLIGHT"):
                part = {}
        elif key == "END":
            if what == "VEVENT":
                if cur is not None and "DTSTART" in cur:
                    out.append(cur)
                    items += 1
                    if items >= MAX_ITEMS:
                        break
                cur = None
            elif cur is not None:
                depth -= 1
            elif what in ("STANDARD", "DAYLIGHT") and part is not None:
                if zid and len(zones) < 200:
                    zones.setdefault(zid, []).append(part)
                part = None
            elif what == "VTIMEZONE":
                zid = ""
        elif cur is None:
            if part is not None:
                part.setdefault(key, (params, value))
            elif key == "TZID":
                zid = value.strip()
            elif key == "X-WR-CALNAME":
                name = _text(value)
        elif not depth:
            if key in ("EXDATE", "RDATE"):
                more = [(params, v) for v in value.split(",", MAX_ITEMS) if v.strip()][:max(0, MAX_ITEMS - items)]
                cur[key] += more
                items += len(more)
            elif key in _KEEP and key not in cur:
                cur[key] = (params, value[:5000])
    own = {}
    for k, parts in zones.items():
        try:
            own[k] = FileZone(parts)
        except ValueError:
            pass
    return name, out, own


def _until(rule: str, z: tzinfo | None) -> datetime | None:
    """规则的截止时间。按 UTC 给的，换成和开始时刻同一种。"""
    m = re.search(r"UNTIL=(\d{8})(T\d{6})?(Z)?", rule, re.I)
    if not m:
        return None
    u = _stamp(m[1] + (m[2] or "T235959").upper())
    return u.replace(tzinfo=timezone.utc).astimezone(z).replace(tzinfo=None) if m[2] and m[3] and z else u


def expand(events: list[dict], own: dict[str, tzinfo], lo: date, hi: date, tz: tzinfo) -> tuple[list[dict], bool]:
    """lo 到 hi（都算在内）之间的日程，按开始时间排序；全天的给日期，其余给 UTC 时刻。第二个值：是否因为太多没有列全。"""
    a, b, budget = datetime.combine(lo, datetime.min.time()), datetime.combine(hi, datetime.min.time()) + timedelta(days=1), [BUDGET]
    out, moved, full = [], set(), False
    ready = []
    day = timedelta(days=1)
    for e in events:
        try:
            start, e["zone"] = _when(e["DTSTART"][1], e["DTSTART"][0], tz, own)
            length = _span(e, start, tz, own)
            uid = e.get("UID", ({}, ""))[1]
            if "RECURRENCE-ID" in e:
                r, rz = _when(e["RECURRENCE-ID"][1], e["RECURRENCE-ID"][0], tz, own)
                moved.add((uid, r.replace(tzinfo=rz).astimezone(timezone.utc).replace(tzinfo=None) if rz else r))
        except (ValueError, OverflowError):
            continue
        ready.append((e, start, length, uid))

    def utc(x: datetime, z) -> datetime:
        return x.replace(tzinfo=z).astimezone(timezone.utc).replace(tzinfo=None) if z else x

    for e, start, length, uid in ready:
        if e.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
            continue
        z, alone = e["zone"], "RECURRENCE-ID" in e
        try:
            times = [start]
            if "RRULE" in e and not alone:
                try:
                    times = Rule(e["RRULE"][1]).between(start, a - length - 2 * day, b + 2 * day, _until(e["RRULE"][1], z), budget)
                    times = list(times)
                except Spent:
                    full = True
                    continue
                except ValueError:  # 看不懂的规则：至少把第一次放上
                    times = [start]
            skip, off = set(), set()
            for p, v in e["EXDATE"]:
                x, xz = _when(v, p, tz, own)
                if z and xz is None:  # 只写了日期：那天的都去掉
                    off.add(x.date())
                else:
                    skip.add(utc(x, xz))
            for p, v in e["RDATE"]:
                x, xz = _when(v.split("/")[0], p, tz, own)
                times.append(x.replace(tzinfo=xz).astimezone(z).replace(tzinfo=None) if xz and z else x)
            for x in dict.fromkeys(times):
                u = utc(x, z)
                if u in skip or x.date() in off or not alone and (uid, u) in moved:
                    continue
                local = u.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None) if z else x
                if local >= b or local + max(length, timedelta(minutes=1)) <= a:
                    continue
                item = {"title": _text(e.get("SUMMARY", ({}, ""))[1])[:500], "start": f"{u:%Y-%m-%dT%H:%M:%SZ}" if z else f"{x:%Y-%m-%d}"}
                if z and length:
                    item["end"] = f"{u + length:%Y-%m-%dT%H:%M:%SZ}"
                elif not z and length > day:  # 规范里结束那天不算在内
                    item["end"] = f"{x + length - day:%Y-%m-%d}"
                for k, name, n in (("LOCATION", "place", 300), ("DESCRIPTION", "note", 2000), ("URL", "url", 1000)):
                    if e.get(k) and (t := _text(e[k][1])[:n]):
                        item[name] = t
                if not str(item.get("url", "http")).startswith("http"):
                    del item["url"]
                out.append(item)
        except (ValueError, OverflowError):
            continue
        if len(out) >= MAX_EVENTS:
            full = True
            break
    return sorted(out[:MAX_EVENTS], key=lambda i: i["start"]), full
