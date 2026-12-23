"""HTML → 正文 JSON（导入 .html / Notion HTML 导出包）。只保留语义结构，样式与脚本全部丢弃。"""
from html.parser import HTMLParser

SKIP = {"script", "style", "head", "noscript", "template", "svg"}
VOID = {"br", "img", "hr", "input", "meta", "link", "source", "col", "wbr"}
MARK = {"strong": "bold", "b": "bold", "em": "italic", "i": "italic", "u": "underline", "s": "strike", "del": "strike", "strike": "strike", "code": "code"}


class _El:
    __slots__ = ("tag", "attrs", "kids")

    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.kids = tag, dict(attrs), []


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _El("root", [])
        self.stack = [self.root]
        self.title = ""

    def handle_starttag(self, tag, attrs):
        el = _El(tag, attrs)
        if tag in ("p", "li", "td", "th", "tr") and self.stack[-1].tag == tag:
            self.stack.pop()
        self.stack[-1].kids.append(el)
        if tag not in VOID:
            self.stack.append(el)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.stack[-1].tag == "title":
            self.title += data
        self.stack[-1].kids.append(data)


def _inline(kids, marks, pre=False) -> list[dict]:
    out = []
    for k in kids:
        if isinstance(k, str):
            s = k if pre else " ".join(k.replace("\n", " ").split(" "))
            if s and (s.strip() or out):
                out.append({"type": "text", "text": s, **({"marks": marks} if marks else {})})
        elif k.tag == "br":
            out.append({"type": "hardBreak"})
        elif k.tag in SKIP or k.tag == "img":
            continue
        elif k.tag == "a" and k.attrs.get("href"):
            out += _inline(k.kids, [*marks, {"type": "link", "attrs": {"href": k.attrs["href"]}}], pre)
        elif k.tag in MARK and not any(m["type"] == MARK[k.tag] for m in marks):
            out += _inline(k.kids, [*marks, {"type": MARK[k.tag]}], pre)
        else:
            out += _inline(k.kids, marks, pre)
    return out


def _para(kids) -> list[dict]:
    c = _inline(kids, [])
    while c and c[-1]["type"] == "text" and not c[-1]["text"].strip():
        c.pop()
    return [{"type": "paragraph", "content": c}] if c else []


BLOCK = {"p", "div", "section", "article", "main", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "pre", "table", "figure", "details", "aside", "hr", "body", "html", "nav", "img"}


def _blocks(kids) -> list[dict]:
    out, buf = [], []

    def flush():
        nonlocal buf
        out.extend(_para(buf))
        buf = []

    for k in kids:
        if isinstance(k, str) or k.tag not in BLOCK:
            if not isinstance(k, str) and k.tag in SKIP:
                continue
            if not isinstance(k, str) and _has_block(k):
                flush()
                out.extend(_blocks(k.kids))
            else:
                buf.append(k)
            continue
        flush()
        t = k.tag
        if t == "img":
            if k.attrs.get("src"):
                name, mime = k.attrs.get("data-name"), k.attrs.get("data-mime") or "image/"
                kind = next((x for x in ("image", "video", "audio") if mime.startswith(x + "/")), "file")
                out.append({"type": kind, "attrs": {"src": k.attrs["src"], "caption": k.attrs.get("alt") or None, **({"name": name} if name else {})}})
        elif t == "hr":
            out.append({"type": "horizontalRule"})
        elif t[0] == "h" and t[1:].isdigit():
            c = _inline(k.kids, [])
            if c:
                out.append({"type": "heading", "attrs": {"level": min(int(t[1]), 4)}, "content": c})
        elif t in ("ul", "ol"):
            items, todo = [], False
            for li in k.kids:
                if isinstance(li, str) or li.tag != "li":
                    continue
                box = _checkbox(li)
                todo = todo or box is not None
                body = _blocks(li.kids) or [{"type": "paragraph"}]
                if body[0]["type"] != "paragraph":
                    body.insert(0, {"type": "paragraph"})
                items.append((box, body))
            if items:
                out.append({"type": "taskList", "content": [{"type": "taskItem", "attrs": {"checked": bool(b)}, "content": c} for b, c in items]} if todo else
                           {"type": "orderedList" if t == "ol" else "bulletList", "content": [{"type": "listItem", "content": c} for _, c in items]})
        elif t == "blockquote":
            out.append({"type": "blockquote", "content": _blocks(k.kids) or [{"type": "paragraph"}]})
        elif t == "aside":
            out.append({"type": "callout", "attrs": {"icon": "💡"}, "content": _blocks(k.kids) or [{"type": "paragraph"}]})
        elif t == "pre":
            code = "".join(x.get("text", "\n") for x in _inline(k.kids, [], True)).strip("\n")
            inner = next((x for x in k.kids if not isinstance(x, str) and x.tag == "code"), k)
            lang = next((c[9:] for c in (inner.attrs.get("class") or "").split() if c.startswith("language-")), None)
            out.append({"type": "codeBlock", "attrs": {"language": lang}, **({"content": [{"type": "text", "text": code}]} if code else {})})
        elif t == "details":
            summary = next((x for x in k.kids if not isinstance(x, str) and x.tag == "summary"), None)
            rest = [x for x in k.kids if x is not summary]
            sc = _inline(summary.kids, []) if summary else []
            out.append({"type": "toggle", "attrs": {"level": 0, "open": True}, "content": [{"type": "toggleSummary", **({"content": sc} if sc else {})}, {"type": "toggleContent", "content": _blocks(rest) or [{"type": "paragraph"}]}]})
        elif t == "table":
            rows = []
            for tr in _find(k, "tr"):
                cells = [{"type": "tableHeader" if c.tag == "th" else "tableCell", "content": _para(c.kids) or [{"type": "paragraph"}]} for c in tr.kids if not isinstance(c, str) and c.tag in ("td", "th")]
                if cells:
                    rows.append({"type": "tableRow", "content": cells})
            if rows:
                w = max(len(r["content"]) for r in rows)
                for r in rows:
                    r["content"] += [{"type": "tableCell", "content": [{"type": "paragraph"}]} for _ in range(w - len(r["content"]))]
                out.append({"type": "table", "content": rows})
        else:
            out.extend(_blocks(k.kids))
    flush()
    return out


def _has_block(el) -> bool:
    return any(not isinstance(k, str) and (k.tag in BLOCK or _has_block(k)) for k in el.kids)


def _find(el, tag):
    for k in el.kids:
        if not isinstance(k, str):
            if k.tag == tag:
                yield k
            elif k.tag != "table":
                yield from _find(k, tag)


def _checkbox(li):
    for k in li.kids:
        if not isinstance(k, str):
            if k.tag == "input" and k.attrs.get("type") == "checkbox":
                return "checked" in k.attrs
            if k.tag in ("p", "label", "div", "span"):
                r = _checkbox(k)
                if r is not None:
                    return r
    return None


def parse_html(html: str) -> tuple[str, dict]:
    p = _Tree()
    p.feed(html)
    p.close()
    blocks = _blocks(p.root.kids)
    title = p.title.strip()
    if blocks and blocks[0]["type"] == "heading" and blocks[0]["attrs"]["level"] == 1:
        h = "".join(x.get("text", "") for x in blocks[0].get("content", ()))
        title = title or h
        if h.strip() == title:
            blocks.pop(0)
    return title, {"type": "doc", "content": blocks}
