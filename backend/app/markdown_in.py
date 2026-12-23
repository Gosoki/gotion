"""Markdown → 正文 JSON。用于导入 .md、Notion 导出包、公开 API 写入。"""
import re

from markdown_it import MarkdownIt

_md = MarkdownIt("commonmark", {"html": True, "linkify": False}).enable(["table", "strikethrough"])
_MARKS = {"strong": "bold", "em": "italic", "s": "strike"}
_TASK = re.compile(r"^\[([ xX])\]\s+")
_EMBED = re.compile(r"^!\[\[([0-9a-f]{32})\]\]$")  # 单独一行 ![[数据库 id]]：把数据库放进正文
_INLINE_MATH = re.compile(r"(?<![\\$\w])\$(?=\S)([^$\n]+?)(?<=\S)\$(?![\w$])")


_CJK = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")
_EMOJI = re.compile(r"^([\U0001F000-\U0001FFFF\u2600-\u27BF]\uFE0F?)\s*(?=\S)")


def _lead_emoji(text: str, default: str) -> tuple[str, str]:
    """callout 正文以 emoji 开头时，把它提成图标。"""
    m = _EMOJI.match(text)
    return (m.group(1), text[m.end():]) if m else (default, text)


def _text(s: str, marks: list[dict]) -> list[dict]:
    if not s:
        return []
    if any(m["type"] == "code" for m in marks):
        return [{"type": "text", "text": s, "marks": list(marks)}]
    out, last = [], 0
    for m in _INLINE_MATH.finditer(s):
        if m.start() > last:
            out.append(s[last:m.start()])
        out.append({"type": "mathInline", "attrs": {"latex": m.group(1)}})
        last = m.end()
    if last < len(s):
        out.append(s[last:])
    return [x if isinstance(x, dict) else {"type": "text", "text": x, **({"marks": list(marks)} if marks else {})} for x in out]


def _inline(tok) -> list[dict]:
    """返回行内节点；图片单独以 {"type":"image"} 出现，由上层提成块。"""
    out: list[dict] = []
    marks: list[dict] = []
    for c in tok.children or ():
        if c.type == "text":
            out += _text(c.content, marks)
        elif c.type == "code_inline":
            out.append({"type": "text", "text": c.content, "marks": [*marks, {"type": "code"}]})
        elif c.type == "softbreak":
            out += _text(" ", marks)
        elif c.type == "hardbreak":
            out.append({"type": "hardBreak"})
        elif c.type == "link_open":
            marks.append({"type": "link", "attrs": {"href": c.attrGet("href") or ""}})
        elif c.type == "link_close":
            marks = [m for m in marks if m["type"] != "link"]
        elif c.type == "image":
            out.append({"type": "image", "attrs": {"src": c.attrGet("src") or "", "caption": c.content or None}})
        elif c.type == "html_inline":
            h = c.content.lower().strip()
            if h.startswith("<br"):
                out.append({"type": "hardBreak"})
            elif h == "<u>":
                marks.append({"type": "underline"})
            elif h == "</u>":
                marks = [m for m in marks if m["type"] != "underline"]
        elif c.type.endswith("_open") and c.tag in _MARKS:
            marks.append({"type": _MARKS[c.tag]})
        elif c.type.endswith("_close") and c.tag in _MARKS:
            marks = [m for m in marks if m["type"] != _MARKS[c.tag]]
    return out


def _paragraphs(inline: list[dict]) -> list[dict]:
    """把混在行内的图片提成独立块。"""
    out, buf = [], []
    for n in inline:
        if n["type"] == "image":
            if buf:
                out.append({"type": "paragraph", "content": buf})
                buf = []
            out.append(n)
        else:
            buf.append(n)
    if buf or not out:
        out.append({"type": "paragraph", **({"content": buf} if buf else {})})
    return [p for p in out if p["type"] != "paragraph" or p.get("content") or len(out) == 1]


class _Parser:
    def __init__(self, tokens):
        self.t, self.i = tokens, 0

    def until(self, close: str | None) -> list[dict]:
        out: list[dict] = []
        while self.i < len(self.t):
            tok = self.t[self.i]
            if tok.type == close:
                self.i += 1
                return out
            out += self.block(tok)
        return out

    def block(self, tok) -> list[dict]:
        ty = tok.type
        self.i += 1
        if ty == "paragraph_open":
            inline = self.t[self.i]
            self.i += 2
            m = _block_math(inline.content.strip())
            if m is not None:
                return [{"type": "mathBlock", "attrs": {"latex": m}}]
            m = _EMBED.match(inline.content.strip())
            if m:
                return [{"type": "database", "attrs": {"databaseId": m.group(1)}}]
            return _paragraphs(_inline(inline))
        if ty == "heading_open":
            inline = self.t[self.i]
            self.i += 2
            nodes = _inline(inline)
            content, images = [n for n in nodes if n["type"] != "image"], [n for n in nodes if n["type"] == "image"]
            head = [{"type": "heading", "attrs": {"level": min(int(tok.tag[1]), 4)}, **({"content": content} if content else {})}]
            return (head if content or not images else []) + images
        if ty in ("fence", "code_block"):
            lang = (tok.info or "").strip().split(" ")[0] or None
            code = tok.content.rstrip("\n")
            return [{"type": "codeBlock", "attrs": {"language": lang}, **({"content": [{"type": "text", "text": code}]} if code else {})}]
        if ty == "hr":
            return [{"type": "horizontalRule"}]
        if ty == "blockquote_open":
            inner = self.until("blockquote_close") or [{"type": "paragraph"}]
            first = inner[0].get("content") or []
            m = re.match(r"^\[!(\w+)\][+-]?\s*", first[0]["text"]) if first and first[0]["type"] == "text" else None
            if m:
                icon = {"tip": "💡", "warning": "⚠️", "caution": "🚨", "important": "❗"}.get(m.group(1).lower(), "📌")
                first[0]["text"] = first[0]["text"][m.end():]
                while first and (first[0]["type"] == "hardBreak" or first[0]["type"] == "text" and not first[0]["text"].strip()):
                    first.pop(0)
                if first and first[0]["type"] == "text":
                    icon, first[0]["text"] = _lead_emoji(first[0]["text"].lstrip(), icon)
                if not first:
                    inner = inner[1:] or [{"type": "paragraph"}]
                return [{"type": "callout", "attrs": {"icon": icon}, "content": inner}]
            return [{"type": "blockquote", "content": inner}]
        if ty in ("bullet_list_open", "ordered_list_open"):
            return self.list_block(tok)
        if ty == "table_open":
            return self.table()
        if ty == "html_block":
            return self.html(tok.content)
        if ty == "inline":
            return _paragraphs(_inline(tok))
        return []

    def list_block(self, tok) -> list[dict]:
        ordered = tok.type.startswith("ordered")
        close = tok.type.replace("_open", "_close")
        items: list[tuple[bool | None, list[dict]]] = []
        while self.t[self.i].type != close:
            self.i += 1
            body = self.until("list_item_close") or [{"type": "paragraph"}]
            if body[0]["type"] != "paragraph":
                body.insert(0, {"type": "paragraph"})
            checked = None
            first = body[0].get("content") or []
            if first and first[0]["type"] == "text":
                m = _TASK.match(first[0]["text"])
                if m:
                    checked = m.group(1) != " "
                    first[0]["text"] = first[0]["text"][m.end():]
                    if not first[0]["text"]:
                        first.pop(0)
                    if not first:
                        body[0].pop("content", None)
            items.append((checked, body))
        self.i += 1
        # 一个列表里可能混着任务项与普通项，按连续段拆开
        out: list[dict] = []
        for checked, body in items:
            kind = "taskList" if checked is not None else ("orderedList" if ordered else "bulletList")
            item = {"type": "taskItem", "attrs": {"checked": checked}, "content": body} if checked is not None else {"type": "listItem", "content": body}
            if out and out[-1]["type"] == kind:
                out[-1]["content"].append(item)
            else:
                node = {"type": kind, "content": [item]}
                if kind == "orderedList" and tok.attrGet("start"):
                    node["attrs"] = {"start": int(tok.attrGet("start"))}
                out.append(node)
        return out

    def table(self) -> list[dict]:
        rows, cells = [], []
        while True:
            tok = self.t[self.i]
            self.i += 1
            if tok.type == "table_close":
                return [{"type": "table", "content": rows}] if rows else []
            if tok.type == "tr_open":
                cells = []
            elif tok.type == "tr_close":
                rows.append({"type": "tableRow", "content": cells})
            elif tok.type in ("th_open", "td_open"):
                inline = [n for n in _inline(self.t[self.i]) if n["type"] != "image"]
                self.i += 2
                cells.append({"type": "tableHeader" if tok.type == "th_open" else "tableCell", "content": [{"type": "paragraph", **({"content": inline} if inline else {})}]})

    def html(self, raw: str) -> list[dict]:
        m = re.match(r"\s*<aside>\s*(.*)", raw, re.S | re.I)  # Notion 导出的 callout
        if m:
            inner = re.sub(r"</aside>\s*$", "", m.group(1), flags=re.I).strip()
            body = parse(inner)["content"] if inner else []
            while self.i < len(self.t):  # aside 内有空行时会被拆成多个块
                if re.search(r"</aside>", raw, re.I):
                    break
                tok = self.t[self.i]
                if tok.type == "html_block" and re.match(r"\s*</aside>", tok.content, re.I):
                    self.i += 1
                    break
                body += self.block(tok)
            icon = "💡"
            first = (body[0].get("content") or [{}])[0] if body else {}
            if first.get("type") == "text":
                icon, first["text"] = _lead_emoji(first["text"], icon)
            return [{"type": "callout", "attrs": {"icon": icon}, "content": body or [{"type": "paragraph"}]}]
        m = re.match(r"\s*<details[^>]*>\s*(?:<summary>(.*?)</summary>)?(.*)", raw, re.S | re.I)
        if m:
            title = re.sub(r"<[^<>]+>", "", m.group(1) or "").strip()
            lv = re.search(r"<h([1-4])", m.group(1) or "", re.I)
            rest = m.group(2)
            body = []
            closed = re.search(r"</details>", rest, re.I)
            if closed:
                body = parse(rest[:closed.start()].strip())["content"] if rest[:closed.start()].strip() else []
            else:
                if rest.strip():
                    body = parse(rest.strip())["content"]
                while self.i < len(self.t):
                    tok = self.t[self.i]
                    if tok.type == "html_block" and re.match(r"\s*</details>", tok.content, re.I):
                        self.i += 1
                        break
                    body += self.block(tok)
            return [{"type": "toggle", "attrs": {"level": int(lv.group(1)) if lv else 0, "open": True}, "content": [
                {"type": "toggleSummary", **({"content": [{"type": "text", "text": title}]} if title else {})},
                {"type": "toggleContent", "content": body or [{"type": "paragraph"}]}]}]
        txt = re.sub(r"<[^<>]+>", "", raw).strip()
        return [{"type": "paragraph", "content": [{"type": "text", "text": txt}]}] if txt else []


def _breaks(tokens, keep: bool) -> None:
    """段落里的单个换行：keep 时照原样换行（Obsidian 的习惯）；否则接成一行，中日文之间不添空格。"""
    for t in tokens:
        kids = t.children or []
        for i, c in enumerate(kids):
            if c.type == "softbreak":
                if keep:
                    c.type = "hardbreak"
                elif 0 < i < len(kids) - 1 and _CJK.search(kids[i - 1].content[-1:]) and _CJK.search(kids[i + 1].content[:1]):
                    c.type, c.content = "text", ""


def _block_math(s: str) -> str | None:
    """整段都是 $$…$$ 时，中间的公式。"""
    return s[2:-2].strip() if len(s) >= 4 and s.startswith("$$") and s.endswith("$$") else None


def _unclosed(md: str) -> str:
    """成堆没有收尾的「<!--」这类开头，解析器会从每一个起往后扫到底：把它们当普通文字。"""
    for a, z in (("<!--", "-->"), ("<?", "?>"), ("<![CDATA[", "]]>"), ("<!", ">")):
        cut = md.rfind(z) + 1
        if md.count(a, cut) > 100:
            md = md[:cut] + md[cut:].replace(a, "&lt;" + a[1:])
    return md


def parse(md: str, breaks: bool = False) -> dict:
    # $$ 块内的反斜杠和换行会被 CommonMark 改写，先换成代码围栏再还原
    md = re.sub(r"^\$\$[ \t]*\n(.*?)\n[ \t]*\$\$[ \t]*$", lambda m: f"```__math__\n{m.group(1)}\n```", md.replace("\r\n", "\n"), flags=re.S | re.M)
    tokens = _md.parse(_unclosed(md))
    _breaks(tokens, breaks)
    nodes = _Parser(tokens).until(None)
    out = []
    for n in nodes:
        if n["type"] == "codeBlock" and (n.get("attrs") or {}).get("language") == "__math__":
            n = {"type": "mathBlock", "attrs": {"latex": "".join(x["text"] for x in n.get("content") or ())}}
        out.append(n)
    return {"type": "doc", "content": out}
