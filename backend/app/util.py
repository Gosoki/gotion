"""通用小工具：时间、ID、排序键、文本。"""
import json
import re
import secrets
import time
import unicodedata

import orjson
from fastapi import Response

ID_RE = re.compile(r"^[0-9a-f]{32}$")
POS_RE = re.compile(r"^[0-9A-Za-z]{1,200}$")
_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def now() -> int:
    """毫秒时间戳。全库统一用整数毫秒，前后端无需转换。"""
    return time.time_ns() // 1_000_000


def new_id() -> str:
    """UUIDv7（32 位 hex）：按时间有序，B 树索引友好；前端用同样的格式本地生成。"""
    ms = now()
    rand = secrets.randbits(74)
    value = (ms << 80) | (0x7 << 76) | ((rand >> 62) << 64) | (0b10 << 62) | (rand & ((1 << 62) - 1))
    return f"{value:032x}"


HALF = re.compile(rb"\\\\|\\u[dD][89abAB]..\\u[dD][c-fC-F]..|\\u[dD][89a-fA-F]..", re.S)
_RAW_HALF = re.compile(rb"\xed[\xa0-\xbf].", re.S)  # 正常的 UTF-8 里不会出现，标准库的 json 却照收


def whole(body: bytes) -> bytes:
    """JSON 文字里被截断的半个表情（转义写法和原始字节两种）换成替代符「\\ufffd」。前后一样长。"""
    if b"\\ud" in body or b"\\uD" in body:
        body = HALF.sub(lambda x: rb"\ufffd" if len(x[0]) == 6 else x[0], body)
    return _RAW_HALF.sub(b"\xef\xbf\xbd", body) if b"\xed" in body else body


def dump_json(v) -> str:
    """写进数据库的 JSON。NaN 和半个表情一旦存进去，读的时候整张表都会打不开，所以在这里统一挡住。"""
    try:
        s = json.dumps(v, allow_nan=False)
    except ValueError:
        s = json.dumps(json.loads(json.dumps(v), parse_constant=lambda _: None))
    return whole(s.encode()).decode() if "\\ud" in s else s


def load_json(v):
    if not isinstance(v, (str, bytes)):
        return v  # SQLite 会把单个数字读成数字而不是字符串
    try:
        return orjson.loads(v)
    except ValueError:  # 以前存进去的坏内容：修好再读，不能让整张表打不开
        return orjson.loads(dump_json(json.loads(v)))


def tz_of(settings: dict | None) -> int:
    """用户时区相对 UTC 的分钟数。值由客户端写入，坏的当没设。"""
    try:
        return max(-840, min(840, int((settings or {}).get("tz_offset") or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _odds(raw: bytes, enc: str) -> float:
    """按这种编码读，常用字占多少：两种编码的字节大量重叠，都解得开，只能看读出来像不像话。"""
    try:
        s = raw.decode(enc)
    except UnicodeDecodeError:
        return -1
    good = total = 0
    for c in s:
        if ord(c) < 128:
            continue
        total += 1
        b = c.encode(enc)
        if enc == "cp932":  # 全角标点、假名、第一水准汉字；单字节的半角片假名多半是读错了
            good += len(b) == 2 and (0x81 <= b[0] <= 0x83 or 0x88 <= b[0] <= 0x97)
        else:  # 标点和一级汉字
            good += len(b) == 2 and b[1] >= 0xA1 and (0xA1 <= b[0] <= 0xA3 or 0xB0 <= b[0] <= 0xD7)
        if total >= 20_000:
            break
    return good / total if total else 1


def decode(raw: bytes) -> str | None:
    """文本文件的字节 → 文字。UTF-8 之外，在中文（GB）和日文（Shift-JIS）之间挑更像的那个；都不对就返回 None。"""
    for enc in ("utf-8-sig", *(("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ())):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    zh, ja = _odds(raw, "gb18030"), _odds(raw, "cp932")
    return None if zh < 0 and ja < 0 else raw.decode("cp932" if ja > zh else "gb18030")


def valid_id(v) -> bool:
    return isinstance(v, str) and bool(ID_RE.match(v))


_SPAN = 6  # 追加时按这么多位的整数加减，够排五百多亿条


def _step(key: str, d: int) -> str | None:
    """紧挨在 key 后面（d=1）或前面（d=-1）的键。一条条追加时键长不变；取中点的话每六条就长一位。"""
    skip = "z" if d > 0 else "0"
    i = next((i for i, c in enumerate(key) if c != skip), None)
    if i is None:
        return None
    n = d + sum(_B62.index(c) * 62 ** (_SPAN - 1 - k) for k, c in enumerate(key[i:i + _SPAN]))
    if n % 62 == 0:  # 键不以 0 结尾，否则它前面再也插不进东西
        n += d
    out = ""
    for _ in range(_SPAN):
        n, r = divmod(n, 62)
        out = _B62[r] + out
    return key[:i] + out


def pos_between(a: str | None, b: str | None) -> str:
    """返回严格位于 a、b 之间的排序键（base62 小数），插入任意位置都只需改一行。"""
    a = a or ""
    if b is not None and a >= b:
        b = None
    if not (a and b) and (a or b) and (out := _step(a, 1) if a else _step(b, -1)):
        return out
    out, i = [], 0
    while True:
        lo = _B62.index(a[i]) if i < len(a) else 0
        hi = _B62.index(b[i]) if b is not None and i < len(b) else 62
        if lo == hi:
            out.append(_B62[lo])
        elif hi - lo > 1:
            out.append(_B62[(lo + hi) // 2])
            return "".join(out)
        else:
            out.append(_B62[lo])
            b = None
        i += 1


def pos_sequence(n: int, after: str | None = None) -> list[str]:
    """批量生成 n 个递增的定长排序键，避免连续追加时键越来越长。"""
    width = 1
    while 62**width < (n + 1) * 2:
        width += 1
    step = 62**width // (n + 1)
    prefix = pos_between(after, None) if after else ""
    out = []
    for i in range(1, n + 1):
        v, s = i * step, ""
        for _ in range(width):
            v, r = divmod(v, 62)
            s = _B62[r] + s
        out.append(prefix + s + "V")
    return out


def pos_fill(n: int, a: str | None, b: str | None) -> list[str]:
    """在 a、b 之间均匀排出 n 个尽量短的键。"""
    if n <= 0:
        return []
    mid, left = pos_between(a, b), (n - 1) // 2
    return [*pos_fill(left, a, mid), mid, *pos_fill(n - 1 - left, mid, b)]


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF or 0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF
        or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x3FFFF or o == 0x3005
    )


_KATA = {c: c - 0x60 for c in range(0x30A1, 0x30F7)}  # 片假名 → 平假名，搜索时不分假名


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").lower().translate(_KATA)


def _runs(text: str):
    """切成 (是否CJK, 片段) 序列。"""
    buf, cjk = "", False
    for ch in normalize(text):
        if _is_cjk(ch):
            if buf and not cjk:
                yield False, buf
                buf = ""
            cjk, buf = True, buf + ch
        elif ch.isalnum() or ch == "_":
            if buf and cjk:
                yield True, buf
                buf = ""
            cjk, buf = False, buf + ch
        elif buf:
            yield cjk, buf
            buf = ""
    if buf:
        yield cjk, buf


def search_tokens(text: str) -> str:
    """索引用分词：中日韩按二元组切，西文按词切，结果以空格相连交给数据库全文索引。"""
    out: list[str] = []
    for cjk, run in _runs(text):
        if cjk:
            out.extend(run[i:i + 2] for i in range(len(run)))
        else:
            out.append(run)
    return " ".join(out)


def query_terms(q: str) -> list[tuple[str, bool]]:
    """查询用分词，返回 (词, 是否前缀匹配)。"""
    runs = list(_runs(q))
    out: list[tuple[str, bool]] = []
    for cjk, run in runs:
        if not cjk:
            out.append((run, True))
        elif len(run) == 1:
            out.append((run, True))
        else:
            out.extend((run[i:i + 2], False) for i in range(len(run) - 1))
    return out


def phrase(title: str) -> re.Pattern | None:
    """在文字里找这个名字用的正则。西文要整词匹配（Art 不算出现在 party 里）；单个字、纯数字到处都是，不找。"""
    s = title.strip()
    if len(s) < 2 or not re.search(r"[^\W\d_]", s):
        return None
    edge = r"[0-9A-Za-z_À-ɏ]"
    return re.compile((f"(?<!{edge})" if re.match(edge, s) else "") + re.escape(s) + (f"(?!{edge})" if re.match(edge, s[-1]) else ""), re.I)


def fast(data) -> Response:
    """直接输出 JSON：大响应跳过框架的逐字段转换，整表几千行时差十几倍。"""
    try:
        body = orjson.dumps(data)
    except TypeError:  # orjson 不收超过 64 位的整数
        body = json.dumps(data, ensure_ascii=False).encode()
    return Response(body, media_type="application/json")


def snippet(text: str, q: str, width: int = 120) -> str:
    """截取命中位置附近的原文。"""
    if not text:
        return ""
    low = text.lower()
    pos = low.find(q.lower().strip())
    if pos < 0:
        hits = [low.find(w) for w in q.lower().split() if low.find(w) >= 0]
        pos = min(hits) if hits else 0
    start = max(0, pos - width // 3)
    end = start + width
    return ("…" if start else "") + text[start:end].replace("\n", " ").strip() + ("…" if end < len(text) else "")
