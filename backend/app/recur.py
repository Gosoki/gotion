"""日历的重复规则（RFC 5545 的 RRULE）：只推算要看的那一段。

不限次数的规则直接跳到窗口附近，所以从很多年前开始的日程也不慢；每检查一天记一次账，永远对不上的怪规则推到上限就停，拖不垮服务。
"""
import re
from calendar import isleap, monthrange
from datetime import date, datetime, time, timedelta

DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
_BYDAY = re.compile(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")
_LIMITS = {"BYMONTH": (1, 12), "BYMONTHDAY": (1, 31), "BYYEARDAY": (1, 366), "BYWEEKNO": (1, 53), "BYSETPOS": (1, 366), "BYHOUR": (0, 23), "BYMINUTE": (0, 59), "BYSECOND": (0, 59)}
_SIGNED = ("BYMONTHDAY", "BYYEARDAY", "BYWEEKNO", "BYSETPOS")


class Spent(Exception):
    """推算次数用完了。"""


class Rule:
    """看不懂或不支持的写法抛 ValueError。"""

    def __init__(self, text: str):
        parts = dict(p.upper().split("=", 1) for p in text.strip().rstrip(";").split(";") if "=" in p)
        self.freq, self.wkst = parts.pop("FREQ", ""), DAYS[parts.pop("WKST", "MO")] if parts.get("WKST", "MO") in DAYS else 0
        if self.freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
            raise ValueError("freq")
        self.interval, self.count = int(parts.pop("INTERVAL", 1)), int(parts.pop("COUNT", 0))
        if self.interval < 1 or self.count < 0:
            raise ValueError("interval")
        self.until = parts.pop("UNTIL", None)
        self.byday: list[tuple[int, int]] = []
        for x in filter(None, parts.pop("BYDAY", "").split(",")):
            m = _BYDAY.match(x.strip())
            if not m:
                raise ValueError("byday")
            self.byday.append((int(m[1] or 0), DAYS[m[2]]))
        self.by: dict[str, set[int]] = {}
        for k, v in parts.items():
            if k.startswith("X-"):
                continue
            if k not in _LIMITS:
                raise ValueError(k)
            lo, hi = _LIMITS[k]
            nums = {int(x) for x in v.split(",") if x.strip()}
            if any(not lo <= (abs(n) if k in _SIGNED else n) <= hi for n in nums):
                raise ValueError(k)
            if nums:
                self.by[k] = nums

    def between(self, start: datetime, lo: datetime, hi: datetime, until: datetime | None, budget: list[int]):
        """start 起、落在 lo 到 hi 之间的每一次（都是当地时间）。"""
        by, freq, last = self.by, self.freq, min(hi, until) if until else hi
        months, mdays, ydays, weeks = by.get("BYMONTH"), by.get("BYMONTHDAY"), by.get("BYYEARDAY"), by.get("BYWEEKNO")
        byday = self.byday
        if not (mdays or ydays or weeks or byday):  # 没写哪一天，就跟着第一次的走
            if freq == "WEEKLY":
                byday = [(0, start.weekday())]
            elif freq != "DAILY":
                mdays = {start.day}
                months = months or ({start.month} if freq == "YEARLY" else None)
        plain, nth = {w for n, w in byday if not n or freq in ("DAILY", "WEEKLY")}, [(n, w) for n, w in byday if n and freq in ("MONTHLY", "YEARLY")]
        times = sorted(time(h, m, s) for h in by.get("BYHOUR", {start.hour}) for m in by.get("BYMINUTE", {start.minute}) for s in by.get("BYSECOND", {start.second}))
        if len(times) > 1000:
            raise ValueError("too many times")

        def fits(d: date) -> bool:
            n = monthrange(d.year, d.month)[1]
            if months and d.month not in months or mdays and d.day not in mdays and d.day - n - 1 not in mdays:
                return False
            if ydays or nth:
                y, size = d.timetuple().tm_yday, 366 if isleap(d.year) else 365
                if ydays and y not in ydays and y - size - 1 not in ydays:
                    return False
            if weeks and not self._week(d, weeks):
                return False
            if not byday:
                return True
            if d.weekday() in plain:
                return True
            if nth:  # 第几个星期几：按月数；一年一次又没写月份的，按整年数
                at, total = (d.day, n) if freq == "MONTHLY" or months else (y, size)
                return any(w == d.weekday() and k in ((at - 1) // 7 + 1, -((total - at) // 7) - 1) for k, w in nth)
            return False

        first = start.date()
        step = self.interval
        if freq == "DAILY":
            origin, far = first, (lo.date() - first).days
        elif freq == "WEEKLY":
            origin = first - timedelta(days=(first.weekday() - self.wkst) % 7)
            far = (lo.date() - origin).days // 7
        elif freq == "MONTHLY":
            origin, far = first.year * 12 + first.month - 1, (lo.year - first.year) * 12 + lo.month - first.month
        else:
            origin, far = first.year, lo.year - first.year
        # 限了次数的只能从头数；其余的跳到窗口前一轮
        k = 0 if self.count else max(0, far // step - 1)
        left = self.count or None
        while True:
            try:
                if freq == "DAILY":
                    a = b = origin + timedelta(days=k * step)
                elif freq == "WEEKLY":
                    a = origin + timedelta(days=7 * k * step)
                    b = a + timedelta(days=6)
                elif freq == "MONTHLY":
                    y, m = divmod(origin + k * step, 12)
                    a = date(y, m + 1, 1)
                    b = date(y, m + 1, monthrange(y, m + 1)[1])
                else:
                    a, b = date(origin + k * step, 1, 1), date(origin + k * step, 12, 31)
            except (ValueError, OverflowError):
                return
            if a > last.date():
                return
            k += 1
            if freq == "YEARLY" and months:  # 只看写了的那几个月：生日、节假日日历里全是这种
                look = [date(a.year, m, d + 1) for m in sorted(months) for d in range(monthrange(a.year, m)[1])]
            else:
                look = [a + timedelta(days=i) for i in range((b - a).days + 1)]
            budget[0] -= len(look)
            if budget[0] < 0:
                raise Spent
            got = [datetime.combine(d, t) for d in look if fits(d) for t in times]
            if pos := by.get("BYSETPOS"):
                got = [x for i, x in enumerate(got) if i + 1 in pos or i - len(got) in pos]
            for x in got:
                if x < start:
                    continue
                if x > last:
                    return
                if x >= lo:
                    yield x
                if left is not None:
                    left -= 1
                    if not left:
                        return

    def _week(self, d: date, weeks: set[int]) -> bool:
        """这一天在一年的第几周（一周从 wkst 开始，至少有四天落在新年的那周算第一周）。"""
        def first(y: int) -> date:
            j = date(y, 1, 1)
            off = (j.weekday() - self.wkst) % 7
            return j - timedelta(days=off) if off <= 3 else j + timedelta(days=7 - off)
        a, b = first(d.year), first(d.year + 1) if d.year < 9999 else date.max
        if d < a or d >= b:  # 属于上一年或下一年的周，由那一年去数
            return False
        n = (d - a).days // 7 + 1
        return n in weeks or n - (b - a).days // 7 - 1 in weeks
