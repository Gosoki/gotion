"""属性值的校验与类型转换。"""
import re
from urllib.parse import unquote_plus

from .errors import bad
from .render import parse_when
from .util import new_id, valid_id

COMPUTED = {"title", "formula", "rollup", "created_time", "created_by", "updated_time", "updated_by", "unique_id", "button", "backlinks"}
STORED = {"text", "number", "select", "multi_select", "status", "date", "person", "files", "checkbox", "url", "email", "phone", "relation", "page_ref", "place"}
TYPES = COMPUTED | STORED
LIMITABLE = STORED | {"formula", "rollup", "button"}  # 能设「只读 / 隐藏」的列；创建人这类信息在行上本来就有，藏了列也没用
AUTO_COLORS = ["blue", "green", "orange", "purple", "pink", "yellow", "red", "brown", "gray"]  # 自动配色顺序，与前端 colors.ts 一致
LINK = re.compile(r"\[\[([0-9a-f]{32})\]\]")  # 文本里的链接：存对方的 id，显示时换成它当前的标题
COLORS = ["gray", "brown", "orange", "yellow", "green", "blue", "purple", "pink", "red"]


def _ids(v, limit=5000):
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or len(v) > limit:
        raise bad("invalid_value")
    return list(dict.fromkeys(x for x in v if isinstance(x, str) and 0 < len(x) <= 64)) or None


def link_ids(props: dict, schema: dict) -> set[str]:
    """一行的属性链接到了哪些页面。双向关联在对方那边已有一列，不重复计入；隐藏的列不计入，免得从反向链接里漏出去。"""
    out: set[str] = set()
    for pid, v in props.items():
        s = schema.get(pid)
        if s is None or s.deleted_at or not v or (s.config or {}).get("restrict") == "hidden":
            continue
        if s.type == "text":
            out.update(LINK.findall(v))
        elif s.type == "page_ref" or (s.type == "relation" and not (s.config or {}).get("mirror_id")):
            out.update(i for i in v if valid_id(i))
    return out


_COORD = r"(-?\d{1,3}(?:\.\d+)?)\s*[,，]\s*(-?\d{1,3}(?:\.\d+)?)"
_NAMED = re.compile(rf"^(.*?)\s*[(（]?\s*{_COORD}\s*[)）]?$", re.S)
_MAP_URL = re.compile(rf"^https?://\S*(?:@|[?&](?:q|query|ll|center)=|#map=\d+/){_COORD.replace(',，', ',/')}")


def _latlng(lat, lng) -> dict:
    try:
        a, b = round(float(lat), 7), round(float(lng), 7)
    except (TypeError, ValueError):
        return {}
    return {"lat": a, "lng": b} if -90 <= a <= 90 and -180 <= b <= 180 else {}


def parse_place(s: str) -> dict | None:
    """文字 → 地点：「东京站 (35.68, 139.76)」、纯坐标、带坐标的地图网址，其余只当地名。"""
    s = re.sub(r"\s+", " ", s[:5000].strip())[:2000]  # 先压掉成片的空白：下面的正则遇到它会慢成平方级
    m = _MAP_URL.match(s)
    if m and _latlng(m[1], m[2]):
        name = re.search(r"/place/([^/@?]+)/", s)
        return {**({"name": unquote_plus(name[1])[:300]} if name else {}), **_latlng(m[1], m[2])}
    m = _NAMED.match(s)
    if m and ("." in m[2] or not m[1]) and _latlng(m[2], m[3]):
        return {**({"name": m[1][:300]} if m[1] else {}), **_latlng(m[2], m[3])}
    return {"name": s[:300]} if s else None


def clean(type_: str, v, config: dict | None = None):
    """把前端传来的值规范化成存储形式；空值统一为 None（即删除该键）。"""
    if v is None or v == "" or v == []:
        return None
    if type_ in ("text", "url", "email", "phone"):
        if not isinstance(v, (str, int, float)):
            raise bad("invalid_value", type_)
        return str(v).replace("\x00", "")[:50_000] or None
    if type_ == "number":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
            raise bad("invalid_value", type_)
        return v
    if type_ == "checkbox":
        return True if v is True else None
    if type_ in ("select", "status"):
        if not isinstance(v, str) or len(v) > 64:
            raise bad("invalid_value", type_)
        return v
    if type_ in ("multi_select", "person", "page_ref"):
        return _ids(v)
    if type_ == "relation":
        ids = _ids(v)
        return ids[:1] if ids and (config or {}).get("limit") == 1 else ids
    if type_ == "date":
        if isinstance(v, str):
            v = {"start": v}
        if not isinstance(v, dict) or not parse_when(v.get("start")):
            raise bad("invalid_value", type_)
        out = {"start": v["start"][:40]}
        if v.get("end"):
            if not parse_when(v["end"]):
                raise bad("invalid_value", type_)
            out["end"] = v["end"][:40]
        if v.get("remind"):
            out["remind"] = str(v["remind"])[:8]
        return out
    if type_ == "place":
        if isinstance(v, str):
            return parse_place(v)
        if not isinstance(v, dict):
            raise bad("invalid_value", type_)
        out = {k: str(v[k]).replace("\x00", "").strip()[:n] for k, n in (("name", 300), ("address", 500)) if v.get(k)}
        out |= _latlng(v.get("lat"), v.get("lng"))
        return out or None
    if type_ == "files":
        if not isinstance(v, list):
            raise bad("invalid_value", type_)
        out = []
        for f in v[:200]:
            if isinstance(f, dict) and isinstance(f.get("url"), str) and re.match(r"^(https?://|/api/files/)", f["url"]):
                item = {"name": str(f.get("name") or "")[:300], "url": f["url"][:2000]}
                for k in ("mime", "size"):
                    if f.get(k):
                        item[k] = f[k]
                out.append(item)
        return out or None
    raise bad("invalid_value", f"{type_} is computed")


_TRUE = {"true", "yes", "1", "✓", "✔", "是", "はい", "x", "on", "done", "完成"}


def to_plain(type_: str, v, config: dict, users: dict[str, str], titles: dict[str, str]) -> str:
    if v is None:
        return ""
    if type_ in ("select", "status", "multi_select"):
        names = {o["id"]: o.get("name", "") for o in (config or {}).get("options", [])}
        return ", ".join(filter(None, (names.get(i, "") for i in (v if isinstance(v, list) else [v]))))
    if type_ == "date":
        return v.get("start", "") + (f" → {v['end']}" if v.get("end") else "")
    if type_ == "person":
        return ", ".join(users.get(i, "") for i in v)
    if type_ in ("relation", "page_ref", "backlinks"):
        return ", ".join(filter(None, (titles.get(i, "") for i in v)))
    if type_ == "files":
        return ", ".join(f.get("name") or f.get("url", "") for f in v)
    if type_ == "checkbox":
        return "Yes" if v else ""
    if type_ == "place":
        at = f"{v['lat']}, {v['lng']}" if "lat" in v else ""
        name = v.get("name") or v.get("address") or ""
        return f"{name} ({at})" if name and at else name or at
    if type_ == "number":
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
    return LINK.sub(lambda m: titles.get(m[1], ""), str(v)) if type_ == "text" else str(v)


def parse_number(s: str):
    s = re.sub(r"[,\s，¥￥$€£%円元]", "", s)
    try:
        f = float(s)
        return int(f) if f.is_integer() and abs(f) < 1e15 else (f if f == f and abs(f) != float("inf") else None)
    except ValueError:
        return None


_DATE = re.compile(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?(?:[T\s]+(\d{1,2}):(\d{2}))?")
_DATE_EN = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s*(\d{4})(?:\s+(\d{1,2}):(\d{2})(?:\s*([AP]M))?)?", re.I)
_MONTHS = "january february march april may june july august september october november december".split()


def parse_date(s: str):
    found = []
    for m in _DATE.finditer(s):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        if 1 <= mo <= 12 and 1 <= d <= 31:
            found.append(f"{y:04d}-{mo:02d}-{d:02d}" + (f"T{int(m[4]):02d}:{m[5]}:00.000Z" if m[4] else ""))
    if not found:
        for m in _DATE_EN.finditer(s):
            h = int(m[4]) % 12 + (12 if (m[6] or "").upper() == "PM" else 0) if m[4] and m[6] else (int(m[4]) if m[4] else None)
            found.append(f"{int(m[3]):04d}-{_MONTHS.index(m[1].lower()) + 1:02d}-{int(m[2]):02d}" + (f"T{h:02d}:{m[5]}:00.000Z" if h is not None else ""))
    found = [f for f in found if parse_when(f)]
    if not found:
        return None
    return {"start": found[0], **({"end": found[1]} if len(found) > 1 and found[1] > found[0] else {})}


class OptionPool:
    """按名字取选项 id，不存在就新建。"""

    def __init__(self, config: dict | None):
        self.config = {**(config or {})}
        self.options = [dict(o) for o in self.config.get("options", [])]
        self.by_name = {o.get("name", "").strip().lower(): o["id"] for o in self.options}

    def id(self, name: str) -> str | None:
        name = name.strip()
        if not name:
            return None
        k = name.lower()
        if k not in self.by_name:
            opt = {"id": new_id()[-12:], "name": name[:100], "color": AUTO_COLORS[len(self.options) % len(AUTO_COLORS)]}
            if any("group" in o for o in self.options):
                opt["group"] = "todo"
            self.options.append(opt)
            self.by_name[k] = opt["id"]
        return self.by_name[k]

    def result(self) -> dict:
        return {**self.config, "options": self.options}


def from_plain(type_: str, s: str, pool: OptionPool | None = None, users_by_name: dict[str, str] | None = None, titles_by_name: dict[str, str] | None = None):
    s = (s or "").strip()
    if not s:
        return None
    if type_ == "number":
        return parse_number(s)
    if type_ == "checkbox":
        return True if s.lower() in _TRUE else None
    if type_ in ("select", "status"):
        return pool.id(s) if pool else None
    if type_ == "multi_select":
        return list(dict.fromkeys(filter(None, (pool.id(x) for x in re.split(r"[,，、;；\n]", s))))) or None if pool else None
    if type_ == "date":
        return parse_date(s)
    if type_ == "person":
        return [users_by_name[x.strip().lower()] for x in re.split(r"[,，]", s) if x.strip().lower() in (users_by_name or {})] or None
    if type_ in ("relation", "page_ref"):
        return [titles_by_name[x.strip().lower()] for x in re.split(r"[,，]", s) if x.strip().lower() in (titles_by_name or {})] or None
    if type_ == "place":
        return parse_place(s)
    if type_ == "files":
        return [{"name": s.rsplit("/", 1)[-1][:200], "url": s}] if re.match(r"^(https?:|/)", s) else None
    return s


def convert(from_type: str, to_type: str, v, config: dict, pool: OptionPool | None, users: dict, titles: dict, users_by_name: dict, titles_by_name: dict):
    """尽量保留语义的类型转换；转不过去的值丢弃（前端持有旧值，可撤销）。"""
    if v is None:
        return None
    if from_type == to_type:
        return v
    if {from_type, to_type} <= {"select", "status", "multi_select"}:
        if from_type == "multi_select":
            return v[0] if v else None
        return [v] if to_type == "multi_select" else v
    if {from_type, to_type} == {"relation", "page_ref"}:
        return [i for i in v if valid_id(i)]
    if to_type == "text" and from_type in ("relation", "page_ref"):
        return ", ".join(f"[[{i}]]" for i in v if valid_id(i)) or None  # 变成文字后仍然是链接
    if from_type == "text" and to_type in ("relation", "page_ref"):
        named = from_plain(to_type, LINK.sub(",", v), None, users_by_name, titles_by_name) or []
        return list(dict.fromkeys([*LINK.findall(v), *named])) or None
    if to_type == "checkbox" and from_type == "number":
        return True if v else None
    if to_type == "number" and from_type == "checkbox":
        return 1
    return from_plain(to_type, to_plain(from_type, v, config, users, titles), pool, users_by_name, titles_by_name)
