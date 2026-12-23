"""Evernote（.enex）→ 笔记列表。正文是 XHTML 的变体，换成普通 HTML 后交给 html_in。"""
import base64
import binascii
import hashlib
import mimetypes
import re
from datetime import datetime, timedelta
from html import escape
from urllib.parse import quote
from xml.etree import ElementTree as ET

from .errors import bad
from .html_in import parse_html

_DOCTYPE = re.compile(rb"<!DOCTYPE[^>\[]*>", re.I)
_MEDIA = re.compile(r"<en-media\b([^>]*?)/?>(?:\s*</en-media>)?", re.I)
_TODO_LINE = re.compile(r"<(div|p)\b[^>]*>\s*<en-todo\b([^>]*?)/?>(?:\s*</en-todo>)?(.*?)</\1>", re.I | re.S)
_TODO = re.compile(r"<en-todo\b([^>]*?)/?>(?:\s*</en-todo>)?", re.I)
_CHECKED = re.compile(r"""checked\s*=\s*["']true["']""", re.I)
_HASH = re.compile(r"""hash\s*=\s*["']([0-9a-f]{32})["']""", re.I)
_LI = re.compile(r"""(<li\b[^>]*--en-checked:\s*(true|false)[^>]*>)""", re.I)


def _time(s: str | None, tz: int) -> str | None:
    try:
        return datetime.strptime(s or "", "%Y%m%dT%H%M%SZ").__add__(timedelta(minutes=tz)).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def _merge_todos(blocks: list[dict]) -> list[dict]:
    """一行一个的待办并成一份清单。"""
    out: list[dict] = []
    for b in blocks:
        if b["type"] == "taskList" and out and out[-1]["type"] == "taskList":
            out[-1]["content"] += b["content"]
        else:
            out.append(b)
    return out


def parse_enex(data: bytes, prefix: str, tz: int = 0) -> tuple[list[dict], dict[str, bytes]]:
    """返回 ([{title, tags, created, url, doc}], 附件)；附件以 prefix 开头命名，正文里用同样的名字引用。tz：用户时区相对 UTC 的分钟数。"""
    data = _DOCTYPE.sub(b"", data, count=1)
    if b"<!" in data.partition(b"<en-export")[0]:  # 内部子集里能定义实体，正常导出没有
        raise bad("parse_failed", "enex")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise bad("parse_failed", "enex") from e
    notes, files = [], {}
    for n, note in enumerate(root.iter("note")):
        media: dict[str, tuple[str, str, str]] = {}
        for r in note.findall("resource"):
            try:
                raw = base64.b64decode(re.sub(r"\s", "", r.findtext("data") or ""))
            except (binascii.Error, ValueError):
                continue
            if not raw:
                continue
            h, mime = hashlib.md5(raw, usedforsecurity=False).hexdigest(), (r.findtext("mime") or "").strip()
            name = (r.findtext("resource-attributes/file-name") or "").strip().replace("/", "_") or f"{h[:8]}{mimetypes.guess_extension(mime) or ''}"
            path = f"{prefix}{n}/{h[:6]}/{name}"
            files[path], media[h] = raw, (path, name, mime)
        used: set[str] = set()

        def embed(h: str) -> str:
            if h not in media:
                return ""
            used.add(h)
            path, name, mime = media[h]
            return f'<img src="{escape(quote(path))}" data-name="{escape(name)}" data-mime="{escape(mime)}">'
        html = note.findtext("content") or ""
        html = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>", "", html)
        html = _MEDIA.sub(lambda m: embed((_HASH.search(m[1]) or [None, ""])[1].lower()), html)
        box = lambda on: f'<input type="checkbox"{" checked" if on else ""}>'  # noqa: E731
        html = _TODO_LINE.sub(lambda m: f"<ul><li>{box(_CHECKED.search(m[2]))}{_TODO.sub('', m[3])}</li></ul>", html)
        html = _TODO.sub(lambda m: "☑ " if _CHECKED.search(m[1]) else "☐ ", html)
        html = _LI.sub(lambda m: m[1] + box(m[2].lower() == "true"), html)
        html += "".join(embed(h) for h in media if h not in used)  # 正文没引用到的附件放在最后
        doc = parse_html(f"<body>{html}</body>")[1]
        notes.append({"title": (note.findtext("title") or "").strip(), "tags": [t.text.strip() for t in note.findall("tag") if t.text and t.text.strip()], "created": _time(note.findtext("created"), tz),
                      "url": (note.findtext("note-attributes/source-url") or "").strip(), "doc": {"type": "doc", "content": _merge_todos(doc["content"])}})
    return notes, files
