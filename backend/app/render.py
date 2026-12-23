"""正文 JSON → 纯文本 / Markdown / HTML，以及从正文提取链接、提及、提醒、文件引用。"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from urllib.parse import quote

from .ydoc import walk

BLOCK_BREAK = {"paragraph", "heading", "toggleSummary", "codeBlock", "tableRow", "bookmark", "file", "image", "mathBlock", "listItem", "taskItem", "button", "tab"}


def _date_label(a: dict) -> str:
    out = a.get("start") or ""
    if a.get("end"):
        out += f" → {a['end']}"
    return out.replace("T", " ")


def to_text(doc: dict, names: dict[str, str] | None = None) -> str:
    names = names or {}
    out: list[str] = []

    def visit(n: dict):
        t, a = n.get("type"), n.get("attrs") or {}
        if t == "text":
            out.append(n.get("text", ""))
        elif t == "mention":
            out.append(_date_label(a) if a.get("kind") == "date" else f":{a.get('label') or ''}:" if a.get("kind") == "emoji" else ("@" if a.get("kind") == "user" else "") + (names.get(a.get("id")) or a.get("label") or ""))
        elif t in ("mathInline", "mathBlock"):
            out.append(a.get("latex") or "")
        elif t == "hardBreak":
            out.append("\n")
        elif t == "bookmark":
            out.append(" ".join(filter(None, (a.get("title"), a.get("description"), a.get("url")))))
        elif t in ("file", "image", "video", "audio"):
            out.append(" ".join(filter(None, (a.get("name"), a.get("caption")))))
        elif t in ("button", "tab"):
            out.append(a.get("label") or "")
        elif t == "tableCell" or t == "tableHeader":
            for c in n.get("content") or ():
                visit(c)
            if out and out[-1] == "\n":
                out.pop()
            out.append("\t")
            return
        for c in n.get("content") or ():
            visit(c)
        if t in BLOCK_BREAK and out and not out[-1].endswith("\n"):
            out.append("\n")

    visit(doc)
    return re.sub(r"\n{2,}", "\n", "".join(out)).strip()


@dataclass
class Refs:
    pages: set[str] = field(default_factory=set)
    users: set[str] = field(default_factory=set)
    reminders: list[tuple[str, str, str | None]] = field(default_factory=list)  # (来源键, 开始时间, 提前量)
    synced: set[str] = field(default_factory=set)


_PAGE_HREF = re.compile(r"/p/([0-9a-f]{32})")


def extract_refs(doc: dict) -> Refs:
    r = Refs()
    for n in walk(doc):
        a = n.get("attrs") or {}
        t = n.get("type")
        if t == "mention":
            if a.get("kind") == "user" and a.get("id"):
                r.users.add(a["id"])
            elif a.get("kind") == "page" and a.get("id"):
                r.pages.add(a["id"])
            elif a.get("kind") == "date" and a.get("remind") and a.get("start"):
                r.reminders.append((f"m:{a.get('uid') or a['start']}", a["start"], a["remind"]))
        elif t == "pageLink" and a.get("pageId"):
            r.pages.add(a["pageId"])
        elif t == "database" and a.get("databaseId"):
            r.pages.add(a["databaseId"])
        elif t == "syncedBlock" and a.get("docId"):
            r.synced.add(a["docId"])
        for m in n.get("marks") or ():
            if m["type"] == "link":
                hit = _PAGE_HREF.search((m.get("attrs") or {}).get("href") or "")
                if hit:
                    r.pages.add(hit.group(1))
    return r


class Ctx:
    """渲染上下文：把 id 翻成名字和链接。"""

    def __init__(self, titles: dict[str, str] | None = None, users: dict[str, str] | None = None, page_href=None, file_href=None, synced=None):
        self.titles, self.users = titles or {}, users or {}
        self.page_href = page_href or (lambda pid: f"/p/{pid}")
        self.file_href = file_href or (lambda src: src)
        self.synced = synced or (lambda doc_id: None)

    def title(self, pid):
        return self.titles.get(pid) or "Untitled"


def _mention_label(a: dict, ctx: Ctx) -> str:
    if a.get("kind") == "user":
        return "@" + (ctx.users.get(a.get("id")) or a.get("label") or "")
    if a.get("kind") == "page":
        return ctx.title(a.get("id"))
    if a.get("kind") == "emoji":
        return f":{a.get('label') or ''}:"
    return "@" + _date_label(a)


# ── Markdown ─────────────────────────────────────────────
_MD_ESC = re.compile(r"([\\`*_\[\]<>])")


def _md_inline(nodes: list[dict], ctx: Ctx) -> str:
    out = []
    for n in nodes or ():
        t, a = n.get("type"), n.get("attrs") or {}
        if t == "text":
            marks = {m["type"]: m.get("attrs") or {} for m in n.get("marks") or ()}
            raw = n["text"]
            if "code" in marks:
                s = f"`{raw}`"
            else:
                core = raw.strip()
                lead, tail = (raw[:raw.index(core)], raw[raw.index(core) + len(core):]) if core else (raw, "")
                s = _MD_ESC.sub(r"\\\1", core)
                if s:
                    if "bold" in marks:
                        s = f"**{s}**"
                    if "italic" in marks:
                        s = f"*{s}*"
                    if "strike" in marks:
                        s = f"~~{s}~~"
                    if "underline" in marks:
                        s = f"<u>{s}</u>"
                    if "highlight" in marks:
                        s = f"=={s}=="
                s = lead + s + tail
            if "link" in marks:
                s = f"[{s}]({marks['link'].get('href', '')})"
            out.append(s)
        elif t == "hardBreak":
            out.append("  \n")
        elif t == "mathInline":
            out.append(f"${a.get('latex', '')}$")
        elif t == "mention":
            label = _mention_label(a, ctx)
            out.append(f"[{label}]({ctx.page_href(a.get('id'))})" if a.get("kind") == "page" else label)
    return "".join(out)


def to_markdown(doc: dict, ctx: Ctx | None = None) -> str:
    ctx = ctx or Ctx()

    def blocks(nodes, sep="\n\n") -> str:
        return sep.join(s for s in (block(n) for n in nodes or ()) if s is not None)

    def indent(s: str, pad: str) -> str:
        return "\n".join((pad + ln) if ln else ln for ln in s.split("\n"))

    def items(n, marker) -> str:
        out = []
        for i, li in enumerate(n.get("content") or ()):
            m = marker(i, li)
            body = li.get("content") or []
            head = _md_inline(body[0].get("content"), ctx) if body and body[0]["type"] == "paragraph" else ""
            rest = body[1:] if body and body[0]["type"] == "paragraph" else body
            s = m + head
            if rest:
                s += "\n" + indent(blocks(rest, "\n"), "    ")
            out.append(s)
        return "\n".join(out)

    def block(n) -> str | None:
        t, a, c = n.get("type"), n.get("attrs") or {}, n.get("content") or []
        if t == "paragraph":
            return "    " * 0 + _md_inline(c, ctx)
        if t == "heading":
            return "#" * (a.get("level") or 1) + " " + _md_inline(c, ctx)
        if t == "bulletList":
            return items(n, lambda i, li: "- ")
        if t == "orderedList":
            return items(n, lambda i, li: f"{(a.get('start') or 1) + i}. ")
        if t == "taskList":
            return items(n, lambda i, li: "- [x] " if (li.get("attrs") or {}).get("checked") else "- [ ] ")
        if t == "blockquote":
            return "\n".join("> " + ln for ln in blocks(c).split("\n"))
        if t == "callout":
            icon = a.get("icon") or "💡"
            icon = "" if icon.startswith(("lucide:", "/")) else icon + " "
            return "> [!NOTE]\n" + "\n".join("> " + ln for ln in (icon + blocks(c)).split("\n"))
        if t == "toggle":
            summary = _md_inline((c[0].get("content") if c else []) or [], ctx)
            body = blocks((c[1].get("content") if len(c) > 1 else []) or [])
            level = a.get("level") or 0
            tag = f"<h{level}>{summary}</h{level}>" if level else summary
            return f"<details>\n<summary>{tag}</summary>\n\n{body}\n\n</details>"
        if t == "codeBlock":
            code = "".join(x.get("text", "") for x in c)
            fence = "```" + ("`" * max(0, max((len(m) for m in re.findall(r"`+", code)), default=0) - 2))
            return f"{fence}{a.get('language') or ''}\n{code}\n{fence}"
        if t == "horizontalRule":
            return "---"
        if t == "mathBlock":
            return f"$$\n{a.get('latex') or ''}\n$$"
        if t == "image":
            return f"![{a.get('caption') or a.get('name') or ''}]({ctx.file_href(a.get('src') or '')})"
        if t in ("video", "audio", "file"):
            return f"[{a.get('name') or t}]({ctx.file_href(a.get('src') or '')})"
        if t == "bookmark":
            return f"[{a.get('title') or a.get('url')}]({a.get('url')})"
        if t == "embed":
            return f"[{a.get('url')}]({a.get('url')})"
        if t == "pageLink":
            return f"[{ctx.title(a.get('pageId'))}]({ctx.page_href(a.get('pageId'))})"
        if t == "database":
            return f"[{ctx.title(a.get('databaseId'))}]({ctx.page_href(a.get('databaseId'))})"
        if t == "table":
            rows = [[_md_inline([x for p in cell.get("content") or () for x in p.get("content") or ()], ctx).replace("|", "\\|").replace("\n", " ")
                     for cell in r.get("content") or ()] for r in c]
            if not rows:
                return None
            w = max(len(r) for r in rows)
            rows = [r + [""] * (w - len(r)) for r in rows]
            return "\n".join(["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * w] + ["| " + " | ".join(r) + " |" for r in rows[1:]])
        if t in ("columns", "column", "tabs"):
            return blocks(c)
        if t == "tab":
            return f"**{a.get('label') or ''}**\n\n" + blocks(c)
        if t == "syncedBlock":
            inner = ctx.synced(a.get("docId"))
            return blocks(inner.get("content")) if inner else None
        if t in ("toc", "breadcrumb", "button"):
            return None
        return blocks(c) if c else None

    return blocks(doc.get("content")).strip() + "\n"


# ── HTML ─────────────────────────────────────────────────
_SAFE_URL = re.compile(r"^(https?:|mailto:|tel:|/|#|\./|\.\./|files/|[^:]*$)", re.I)


def safe_url(u: str | None) -> str:
    u = (u or "").strip()
    return escape(u, quote=True) if _SAFE_URL.match(u) else "#"


def _crop(c) -> tuple[str, str]:
    """图片裁剪（前端 editor/crop.ts 的同一套数）：外框与 <img> 的样式。值不对就当没裁。"""
    try:
        x, y, w, h, r, px = (float(c[k]) for k in ("x", "y", "w", "h", "r", "px"))
    except (TypeError, KeyError, ValueError):
        return "", ""
    if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1.001 - x and 0 < h <= 1.001 - y and 0 < r < 1e4 and 0 < px < 1e6):
        return "", ""
    return (f'<div style="position:relative;overflow:hidden;border-radius:6px;width:{px:.0f}px;max-width:100%;aspect-ratio:{r:.5f}">',
            f' style="position:absolute;max-width:none;border-radius:0;width:{100 / w:.3f}%;height:{100 / h:.3f}%;left:{-100 * x / w:.3f}%;top:{-100 * y / h:.3f}%"')


def _html_inline(nodes, ctx: Ctx) -> str:
    out = []
    for n in nodes or ():
        t, a = n.get("type"), n.get("attrs") or {}
        if t == "text":
            s = escape(n["text"])
            for m in n.get("marks") or ():
                ma = m.get("attrs") or {}
                k = m["type"]
                if k in ("bold", "italic", "underline", "strike", "code"):
                    tag = {"bold": "strong", "italic": "em", "underline": "u", "strike": "s", "code": "code"}[k]
                    s = f"<{tag}>{s}</{tag}>"
                elif k == "link":
                    s = f'<a href="{safe_url(ma.get("href"))}" rel="noopener nofollow">{s}</a>'
                elif k == "color" and re.fullmatch(r"[a-z]+", ma.get("color") or ""):
                    s = f'<span class="c-{ma["color"]}">{s}</span>'
                elif k == "highlight" and re.fullmatch(r"[a-z]+", ma.get("color") or ""):
                    s = f'<mark class="bg-{ma["color"]}">{s}</mark>'
            out.append(s)
        elif t == "hardBreak":
            out.append("<br>")
        elif t == "mathInline":
            out.append(f'<code class="math">{escape(a.get("latex") or "")}</code>')
        elif t == "mention":
            label = escape(_mention_label(a, ctx), quote=True)
            if a.get("kind") == "emoji":
                out.append(f'<img class="emoji" src="{safe_url(ctx.file_href(a.get("id") or ""))}" alt="{label}" title="{label}">')
                continue
            out.append(f'<a href="{safe_url(ctx.page_href(a.get("id")))}">{label}</a>' if a.get("kind") == "page" else f'<span class="mention">{label}</span>')
    return "".join(out)


def to_html(doc: dict, ctx: Ctx | None = None) -> str:
    ctx = ctx or Ctx()

    def blocks(nodes) -> str:
        return "\n".join(block(n) for n in nodes or ())

    def block(n) -> str:
        t, a, c = n.get("type"), n.get("attrs") or {}, n.get("content") or []
        if t == "paragraph":
            return f"<p>{_html_inline(c, ctx) or '<br>'}</p>"
        if t == "heading":
            lv = min(max(int(a.get("level") or 1), 1), 4)
            return f"<h{lv}>{_html_inline(c, ctx)}</h{lv}>"
        if t in ("bulletList", "orderedList", "taskList"):
            tag = "ol" if t == "orderedList" else "ul"
            lis = []
            for li in c:
                box = ""
                if t == "taskList":
                    box = f'<input type="checkbox" disabled{" checked" if (li.get("attrs") or {}).get("checked") else ""}> '
                body = li.get("content") or []
                first = _html_inline(body[0].get("content"), ctx) if body and body[0]["type"] == "paragraph" else ""
                lis.append(f"<li>{box}{first}{blocks(body[1:] if first or (body and body[0]['type'] == 'paragraph') else body)}</li>")
            cls = ' class="todo"' if t == "taskList" else ""
            start = f' start="{int(a["start"])}"' if t == "orderedList" and (a.get("start") or 1) != 1 else ""
            return f"<{tag}{cls}{start}>{''.join(lis)}</{tag}>"
        if t == "blockquote":
            return f"<blockquote>{blocks(c)}</blockquote>"
        if t == "callout":
            icon = a.get("icon") or "💡"
            icon = "" if icon.startswith(("lucide:", "/")) else escape(icon)
            return f'<aside class="callout"><span>{icon}</span><div>{blocks(c)}</div></aside>'
        if t == "toggle":
            return f"<details open><summary>{_html_inline((c[0].get('content') if c else []), ctx)}</summary>{blocks(c[1].get('content') if len(c) > 1 else [])}</details>"
        if t == "codeBlock":
            return f'<pre><code class="language-{escape(str(a.get("language") or "text"), quote=True)}">{escape("".join(x.get("text", "") for x in c))}</code></pre>'
        if t == "horizontalRule":
            return "<hr>"
        if t == "mathBlock":
            return f'<pre class="math">{escape(a.get("latex") or "")}</pre>'
        if t == "image":
            cap, box, style = escape(a.get("caption") or ""), *_crop(a.get("crop"))
            return f'<figure>{box}<img{style} src="{safe_url(ctx.file_href(a.get("src") or ""))}" alt="{escape(a.get("caption") or a.get("name") or "", quote=True)}">{"</div>" if box else ""}{f"<figcaption>{cap}</figcaption>" if cap else ""}</figure>'
        if t in ("video", "audio"):
            return f'<{t} controls src="{safe_url(ctx.file_href(a.get("src") or ""))}"></{t}>'
        if t == "file":
            return f'<p><a href="{safe_url(ctx.file_href(a.get("src") or ""))}">📎 {escape(a.get("name") or "file")}</a></p>'
        if t in ("bookmark", "embed"):
            return f'<p><a href="{safe_url(a.get("url"))}" rel="noopener nofollow">{escape(a.get("title") or a.get("url") or "")}</a></p>'
        if t in ("pageLink", "database"):
            pid = a.get("pageId") or a.get("databaseId")
            return f'<p><a href="{safe_url(ctx.page_href(pid))}">{escape(ctx.title(pid))}</a></p>'
        if t == "table":
            rows = "".join("<tr>" + "".join(
                f"<{'th' if x['type'] == 'tableHeader' else 'td'}>{blocks(x.get('content'))}</{'th' if x['type'] == 'tableHeader' else 'td'}>" for x in r.get("content") or ()) + "</tr>" for r in c)
            return f"<table>{rows}</table>"
        if t == "columns":
            return f'<div class="columns">{"".join(f"<div>{blocks(x.get("content"))}</div>" for x in c)}</div>'
        if t == "tabs":
            return "".join(f"<section><h4>{escape((x.get('attrs') or {}).get('label') or '')}</h4>{blocks(x.get('content'))}</section>" for x in c)
        if t == "syncedBlock":
            inner = ctx.synced(a.get("docId"))
            return blocks(inner.get("content")) if inner else ""
        return blocks(c)

    return blocks(doc.get("content"))


HTML_CSS = """body{max-width:760px;margin:48px auto;padding:0 24px;font:16px/1.65 -apple-system,"PingFang SC","Hiragino Sans","Segoe UI",sans-serif;color:#26251f}
h1.title{font-size:2.4em;margin:.2em 0 .6em}h1,h2,h3,h4{line-height:1.3;margin:1.4em 0 .4em}p{margin:.35em 0}a{color:#2f6f62}
pre{background:#f6f5f1;padding:16px;border-radius:8px;overflow:auto;font-size:.88em}code{font-family:ui-monospace,Menlo,monospace;background:#f1efe9;padding:.1em .35em;border-radius:4px;font-size:.88em}pre code{background:none;padding:0}
blockquote{border-left:3px solid #26251f;margin:.6em 0;padding-left:14px}.callout{display:flex;gap:10px;background:#f6f5f1;border-radius:10px;padding:14px 16px;margin:.6em 0}
table{border-collapse:collapse;margin:.8em 0}td,th{border:1px solid #ddd9cf;padding:6px 10px;text-align:left;vertical-align:top}img,video{max-width:100%;border-radius:6px}figure{margin:1em 0}figcaption{color:#8a867a;font-size:.85em}
.columns{display:flex;gap:28px}.columns>div{flex:1;min-width:0}ul.todo{list-style:none;padding-left:4px}hr{border:0;border-top:1px solid #ddd9cf;margin:1.4em 0}.mention{color:#8a867a}img.emoji{height:1.25em;width:auto;vertical-align:-.25em}dl.props{display:grid;grid-template-columns:140px 1fr;gap:4px 12px;font-size:.9em;color:#5d5a50}dl.props dd{margin:0}
@media print{body{margin:0 auto}}"""


def html_page(title: str, icon: str | None, body: str, props_html: str = "", lang="zh-CN") -> str:
    ic = f"{escape(icon)} " if icon and not icon.startswith(("lucide:", "/")) else ""
    return f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title or "Untitled")}</title><style>{HTML_CSS}</style></head><body><h1 class="title">{ic}{escape(title or "Untitled")}</h1>{props_html}{body}</body></html>'


def parse_when(s: str | None) -> tuple[datetime, bool] | None:
    """解析 ISO 日期/时间，返回 (UTC 时间, 是否含时刻)。"""
    if not s:
        return None
    try:
        has_time = "T" in s
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)), has_time
    except ValueError:
        return None


def slug_name(title: str, fallback: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title or "").strip()[:80].strip(". ")
    return s or fallback


def q(path: str) -> str:
    return quote(path)
