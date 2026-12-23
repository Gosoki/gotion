"""CSV / Excel 解析与导入：自动识别列类型，匹配已有列，整体一个事务。"""
import csv
import datetime as dt
import io
import re
import zipfile

from .errors import ApiError, bad
from .util import decode, new_id, pos_sequence
from .values import OptionPool, clean, from_plain, parse_number, whole_date
from .wikilinks import Linker, connect, linkish

MAX_ROWS = 100_000
MAX_CELLS = 10_000_000  # 行数 × 最宽那行的列数
MAX_XLSX = 500 * 1024**2  # xlsx 解压后的总大小


def _collect(rows, cell) -> tuple[list[list[str]], int]:
    """边读边检查：几 KB 的文件也能声明出上亿个单元格，不能等全部读进内存再说。"""
    out, width, blank = [], 0, None
    for r in rows:
        if r is blank:  # openpyxl 用同一个对象表示连续的空行
            continue
        vals = [cell(c) for c in r]
        while vals and not vals[-1]:
            vals.pop()
        if not vals:
            blank = r
            continue
        out.append(vals)
        width = max(width, len(vals))
        if len(out) > MAX_ROWS + 1:
            raise bad("too_many_rows", str(MAX_ROWS))
        if len(out) * width > MAX_CELLS:
            raise bad("too_large")
    return out, width


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if v.time() == dt.time() else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def parse(filename: str, data: bytes, has_header: bool = True) -> tuple[list[str], list[list[str]]]:
    try:
        if filename.lower().endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_XLSX:
                    raise bad("too_large")
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            rows, width = _collect(wb.active.iter_rows(values_only=True), _cell)
            wb.close()
        else:
            if (text := decode(data)) is None:
                raise bad("parse_failed", "encoding")
            sample = text[:20_000]
            delim = max(",\t;", key=lambda d: sample.split("\n", 1)[0].count(d))
            csv.field_size_limit(10_000_000)
            rows, width = _collect(csv.reader(io.StringIO(text), delimiter=delim), str.strip)
    except (ValueError, KeyError, csv.Error, OSError) as e:
        raise bad("parse_failed", str(e)[:200]) from e
    except Exception as e:  # openpyxl 对损坏文件抛出的异常类型不固定
        if type(e).__name__ in ("BadZipFile", "InvalidFileException"):
            raise bad("parse_failed", type(e).__name__) from e
        raise
    if not rows:
        raise bad("empty_file")
    rows = [r + [""] * (width - len(r)) for r in rows]
    if has_header:
        head = [h or f"{i + 1}" for i, h in enumerate(rows[0])]
        return head, rows[1:]
    return [f"{i + 1}" for i in range(width)], rows


_URL = re.compile(r"^https?://\S+$")
_MAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BOOL = {"true", "false", "yes", "no", "是", "否", "はい", "いいえ"}
_BLANK = {"false", "no", "0", "否", "いいえ", "off", "-", "×", "✗", "n"}  # 勾选列里这些就是没勾
_STATUS_NAME = {"status", "状态", "狀態", "ステータス"}
_DONE = re.compile(r"完成|完了|归档|关闭|取消|済|done|complete|closed|archiv|cancel", re.I)
_DOING = re.compile(r"进行|進行|中$|处理|審査|审核|progress|doing|review|active", re.I)
_CURRENCY = {"¥": "CNY", "￥": "CNY", "$": "USD", "€": "EUR", "£": "GBP", "₩": "KRW"}


def guess_config(type_: str, values: list[str], locale: str) -> dict:
    """数字列都带同一种货币符号时，沿用成列的显示格式；文件里小数位数一致的，也照样保留。"""
    vals = [v.lstrip("-+ ") for v in values if v][:2000]
    sign = vals[0][0] if vals else ""
    if type_ == "number" and vals and all(v.endswith(("%", "％")) for v in vals):
        return {"format": "percent"}
    if type_ != "number" or sign not in _CURRENCY or any(not v.startswith(sign) for v in vals):
        return {}
    places = {len(v.partition(".")[2]) for v in vals}
    return {"format": "JPY" if sign in "¥￥" and locale == "ja" and places == {0} else _CURRENCY[sign], **({"decimals": 2} if places == {2} else {})}


def guess_type(values: list[str]) -> str:
    vals = [v for v in values if v]  # 每一格都要看：只看前面一部分的话，后面对不上类型的会丢
    if not vals:
        return "text"
    if all(v.lower() in _BOOL for v in vals):
        return "checkbox"
    # 前导 0 / 超长数字串（电话、编号）保持文本
    if all(parse_number(v) is not None and not re.match(r"^0\d", v) and len(re.sub(r"\D", "", v)) < 16 for v in vals) and len({v.endswith(("%", "％")) for v in vals}) == 1:
        return "number"
    if all(map(whole_date, vals)):
        return "date"
    if all(_URL.match(v) for v in vals):
        return "url"
    if all(_MAIL.match(v) for v in vals):
        return "email"
    if any(map(linkish, vals)):  # 写着链接的，先当文字收下，随后再接上
        return "text"
    uniq = set(vals)
    if len(vals) >= 6 and len(uniq) <= min(20, len(vals) // 3) and all(len(v) <= 30 for v in uniq):
        return "select"
    # 「前端, 紧急」这类重复出现的短词列表
    parts = [[x.strip() for x in v.split(",")] for v in vals]
    words = [x for p in parts for x in p]
    if any(len(p) > 1 for p in parts) and all(0 < len(x) <= 20 for x in words) and len(set(words)) <= max(3, len(words) * 0.75) and len(set(words)) <= 60:
        return "multi_select"
    return "text"


def status_options(values: list[str]) -> list[dict]:
    """按名字猜每个状态属于「未开始 / 进行中 / 已完成」哪一组。"""
    out = []
    for n in dict.fromkeys(v for v in values if v):
        g = "todo" if re.search(r"未|not |todo|to-do", n, re.I) else "done" if _DONE.search(n) else "doing" if _DOING.search(n) else "todo"
        out.append({"id": new_id()[-12:], "name": n[:100], "color": {"todo": "gray", "doing": "blue", "done": "green"}[g], "group": g})
    return sorted(out, key=lambda o: ("todo", "doing", "done").index(o["group"]))


def import_rows(tx, db_id: str, headers: list[str], rows: list[list[str]], *, fresh: bool = False, locale: str = "zh", links: Linker | None = None, kinds: dict[int, str] | None = None, tz: int = 0) -> dict:
    """kinds：已经知道类型的新列（第几列 -> 类型）。fresh：数据库是这次导入刚建的，标题列直接用文件里的列名。links：给了就把格子里写的链接当场接上。"""
    schema = {k: s for k, s in tx.schema(db_id).items() if not s.deleted_at}
    title = next(s for s in schema.values() if s.type == "title")
    limits = tx.access.limits(db_id)
    by_name = {s.name.strip().lower(): s for s in schema.values() if limits.get(s.id) != "hidden"}
    settable = {"title", "text", "number", "select", "multi_select", "status", "date", "checkbox", "url", "email", "phone", "files", "place", *(("page_ref", "relation") if links else ())}
    mapping: list = []
    used, created = set(), 0
    for i, h in enumerate(headers):
        s = by_name.get(h.strip().lower())
        if s and s.id in limits:
            raise ApiError(403, "locked_property", s.name)
        mapping.append(s if s and s.type in settable and s.id not in used else None)
        if mapping[-1]:
            used.add(s.id)
    if title.id not in used:  # 没有同名列时，第一个未匹配的列当标题
        first = next((i for i, m in enumerate(mapping) if m is None and i not in (kinds or {})), None)
        if first is not None:
            mapping[first] = title
            if fresh:
                title.name = headers[first][:200]
    from .perms import CONTENT, EDIT
    for i, m in enumerate(mapping):
        if m is None:
            tx.database(db_id, EDIT)
            col = [r[i] for r in rows]
            if kind := (kinds or {}).get(i):
                config = {}
            elif headers[i].strip().lower() in _STATUS_NAME and 0 < len({v for v in col if v}) <= 20:
                kind, config = "status", {"options": status_options(col)}
            else:
                kind = guess_type(col)
                config = guess_config(kind, col, locale)
            mapping[i] = tx._add_prop(db_id, {"id": new_id()[-12:], "name": headers[i], "type": kind, "config": config})
            created += 1
    pools = {s.id: OptionPool(s.config) for s in mapping if s.type in ("select", "status", "multi_select")}
    from sqlalchemy import func, select
    from .models import Page
    last = tx.db.scalar(select(func.max(Page.position)).where(Page.db_id == db_id))
    positions = pos_sequence(len(rows), last)
    lost, sample = 0, {}  # 认不出来、没放进去的格子：{列名: 例子}
    out, refs = [], {}  # refs：第几行 -> {链接列: 写着的名字}
    for n, (r, pos) in enumerate(zip(rows, positions)):
        name, props = "", {}
        for s, raw in zip(mapping, r):
            if s.type == "title":
                name = raw
            elif raw and s.type in ("page_ref", "relation"):
                refs.setdefault(n, {})[s.id] = raw
            elif raw:
                v = clean(s.type, from_plain(s.type, raw, pools.get(s.id), tz=tz), s.config)
                if v is not None:
                    props[s.id] = v
                if v is None and not (s.type == "checkbox" and raw.lower() in _BLANK) or s.type == "date" and not whole_date(raw):
                    lost += 1
                    if len(sample) < 6:
                        sample.setdefault(s.name, raw[:60])
        out.append((name, props, pos))
    for s in mapping:
        if s.id in pools:
            s.config = pools[s.id].result()
            tx.props[(db_id, s.id)] = s
    ids = tx.bulk_rows(db_id, out)
    if links:
        links.unlinked.clear()
        for n, cells in refs.items():
            tx._set_props(tx.page(ids[n], CONTENT), {k: hit for k, raw in cells.items() if (hit := links.refs(raw, (tx.schema(db_id)[k].config or {}).get("database_id")))}, record=False)
        if any(linkish(raw) for r in rows for raw in r):
            connect(tx, db_id, links, ids=ids)
    return {"rows": len(rows), "columns": created, **({"lost": {"count": lost, "sample": sample}} if lost else {}), **({"unlinked": list(links.unlinked)[:20]} if links and links.unlinked else {})}
