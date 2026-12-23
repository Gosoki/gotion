"""Word（.docx）→ 正文 JSON。保留标题、列表、表格、图片、公式、脚注和文字格式；页眉页脚、批注和版式不要。

带自动编号的标题（第1章、1.2……）编号不在文字里，按编号规则算出来补上。修订记录按「全部接受」处理。
"""
import io
import posixpath
import re
import zipfile
import zlib
from urllib.parse import quote
from xml.etree import ElementTree as ET

from .errors import bad

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "m": "http://schemas.openxmlformats.org/officeDocument/2006/math", "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships", "v": "urn:schemas-microsoft-com:vml", "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006"}
STRICT = {"http://purl.oclc.org/ooxml/wordprocessingml/main": NS["w"], "http://purl.oclc.org/ooxml/officeDocument/math": NS["m"], "http://purl.oclc.org/ooxml/drawingml/main": NS["a"], "http://purl.oclc.org/ooxml/officeDocument/relationships": NS["r"]}
W, M, A, R, V, MC = ("{%s}" % NS[k] for k in ("w", "m", "a", "r", "v", "mc"))
IMG = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff"}
SUP, SUB = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ"), str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
MAX_DEPTH = 60


def _xml(z: zipfile.ZipFile, name: str, room: int):
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > room:
        raise bad("too_large")
    data = z.read(info)
    if b"<!DOCTYPE" in data[:2000]:  # 正常的 Word 文件里没有 DTD，防实体展开攻击
        raise bad("parse_failed", "docx")
    for a, b in STRICT.items():
        data = data.replace(a.encode(), b.encode())
    return ET.fromstring(data)


def _val(el, tag: str, default=None):
    c = el.find(W + tag) if el is not None else None
    return default if c is None else c.get(W + "val", "")


def _on(props, tag: str) -> bool:
    v = _val(props, tag)
    return v is not None and v not in ("0", "false", "off", "none")


def _int(v, default=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ── 公式：OMML → LaTeX ───────────────────────────────────
_ACC = {"\u0302": "hat", "\u0303": "tilde", "\u0304": "bar", "\u0305": "overline", "\u20d7": "vec", "\u0307": "dot", "\u0308": "ddot", "\u030c": "check"}
_NARY = {"∑": "\\sum", "∏": "\\prod", "∫": "\\int", "∬": "\\iint", "∮": "\\oint", "⋃": "\\bigcup", "⋂": "\\bigcap"}
_SYM = {**_NARY, **dict(zip("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ", ("\\" + x for x in "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split()))),
        "≤": "\\le", "≥": "\\ge", "≠": "\\ne", "≈": "\\approx", "∞": "\\infty", "∈": "\\in", "∂": "\\partial", "∇": "\\nabla", "×": "\\times", "⋅": "\\cdot", "·": "\\cdot", "±": "\\pm", "→": "\\to", "⇒": "\\Rightarrow", "∀": "\\forall", "∃": "\\exists", "⊂": "\\subset", "⊆": "\\subseteq",
        "∪": "\\cup", "∩": "\\cap", "∣": "\\mid", "‖": "\\|", "…": "\\dots", "⋯": "\\cdots", "−": "-", "ϵ": "\\epsilon", "ϕ": "\\phi", "∗": "*", "{": "\\{", "}": "\\}", "%": "\\%", "#": "\\#", "&": "\\&", "_": "\\_", "\u2061": "", "\u200b": ""}
_FUNC = {"sin", "cos", "tan", "log", "ln", "exp", "max", "min", "lim", "arg", "det", "sup", "inf", "gcd", "sinh", "cosh", "tanh"}


def _tex_text(s: str) -> str:
    out = ""
    for c in s:
        t = _SYM.get(c, c)
        if out and re.search(r"\\[A-Za-z]+$", out) and re.match(r"[A-Za-z]", t):
            out += " "
        out += t
    return out


def _tex(el, depth=0) -> str:
    if depth > MAX_DEPTH:
        return ""
    sub = lambda tag: _tex(el.find(M + tag), depth + 1) if el.find(M + tag) is not None else ""  # noqa: E731
    prop = lambda pr, tag, d="": (lambda x: d if x is None else x.get(M + "val", ""))(el.find(f"{M}{pr}/{M}{tag}"))  # noqa: E731
    t = el.tag.removeprefix(M)
    if t == "r":
        s = "".join(x.text or "" for x in el.findall(M + "t"))
        plain = el.find(f"{M}rPr/{M}nor") is not None or prop("rPr", "sty") == "p"
        if plain and s.strip() in _FUNC:
            return f"\\{s.strip()} "
        return f"\\mathrm{{{_tex_text(s)}}}" if plain and re.fullmatch(r"[A-Za-z]{2,}", s) else f"\\text{{{s}}}" if re.search(r"[\u3040-\u9fff]", s) else _tex_text(s)
    if t.endswith("Pr"):
        return ""
    if t == "f":
        return f"\\frac{{{sub('num')}}}{{{sub('den')}}}" if prop("fPr", "type") != "noBar" else f"\\binom{{{sub('num')}}}{{{sub('den')}}}"
    if t in ("sSup", "sSub", "sSubSup"):
        base = sub("e")
        base = base if len(base) == 1 or re.fullmatch(r"\\[A-Za-z]+ ?", base) else f"{{{base}}}"
        return base.strip() + (f"_{{{sub('sub')}}}" if t != "sSup" else "") + (f"^{{{sub('sup')}}}" if t != "sSub" else "")
    if t == "sPre":
        return f"{{}}_{{{sub('sub')}}}^{{{sub('sup')}}}{sub('e')}"
    if t == "rad":
        d = sub("deg")
        return f"\\sqrt{f'[{d}]' if d else ''}{{{sub('e')}}}"
    if t == "nary":
        lo, hi, c = sub("sub"), sub("sup"), prop("naryPr", "chr", "∫")
        return _NARY.get(c, c) + (f"_{{{lo}}}" if lo else "") + (f"^{{{hi}}}" if hi else "") + f" {sub('e')}"
    if t == "d":
        a, b, sep = prop("dPr", "begChr", "("), prop("dPr", "endChr", ")"), prop("dPr", "sepChr", "|")
        fence = lambda c: {"": ".", "{": "\\{", "}": "\\}", "‖": "\\|", "⌊": "\\lfloor", "⌋": "\\rfloor", "⌈": "\\lceil", "⌉": "\\rceil", "⟨": "\\langle", "⟩": "\\rangle"}.get(c, c)  # noqa: E731
        return f"\\left{fence(a)} " + f" {_tex_text(sep)} ".join(_tex(e, depth + 1) for e in el.findall(M + "e")) + f" \\right{fence(b)}"
    if t == "func":
        return f"{sub('fName').strip()} {sub('e')}"
    if t == "acc":
        return f"\\{_ACC.get(prop('accPr', 'chr', chr(0x302)), 'hat')}{{{sub('e')}}}"
    if t == "bar":
        return f"\\{'overline' if prop('barPr', 'pos') == 'top' else 'underline'}{{{sub('e')}}}"
    if t in ("limLow", "limUpp"):
        base, lim = sub("e").strip(), sub("lim")
        return (base if base in ("\\lim", "\\max", "\\min", "\\sup", "\\inf") else f"\\{'under' if t == 'limLow' else 'over'}set{{{lim}}}{{{base}}}") + (f"{'_' if t == 'limLow' else '^'}{{{lim}}}" if base in ("\\lim", "\\max", "\\min", "\\sup", "\\inf") else "")
    if t in ("m", "eqArr"):
        rows = [" & ".join(_tex(c, depth + 1) for c in r.findall(M + "e")) for r in el.findall(M + "mr")] if t == "m" else [_tex(e, depth + 1) for e in el.findall(M + "e")]
        env = "matrix" if t == "m" else "aligned"
        return f"\\begin{{{env}}}{' \\\\ '.join(rows)}\\end{{{env}}}"
    out = ""
    for c in el:
        s = _tex(c, depth + 1)
        out += (" " if re.search(r"\\[A-Za-z]+$", out) and re.match(r"[A-Za-z]", s) else "") + s
    return out


def _flat(table: dict) -> list[dict]:
    """表格里的表格：编辑器不支持，内容按顺序摊开，不丢字。"""
    return [b for r in table["content"] for c in r["content"] for b in c["content"] if b.get("content") or b["type"] != "paragraph"]


# ── 文档 ─────────────────────────────────────────────────
class _Docx:
    def __init__(self, data: bytes, prefix: str, room: int):
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data))
            if sum(i.file_size for i in self.z.infolist()) > room:
                raise bad("too_large")
            self.prefix, self.room, self.images = prefix, room, {}
            top = self._rels("_rels/.rels", "")
            self.main = next((t for k, t, _ in top.values() if k.endswith("/officeDocument")), "word/document.xml")
            self.dir = posixpath.dirname(self.main)
            self.body = _xml(self.z, self.main, room)
            self.rels = self._rels(f"{self.dir}/_rels/{posixpath.basename(self.main)}.rels", self.dir)
            by = {k.rsplit("/", 1)[-1]: t for k, t, _ in self.rels.values()}
            self.styles = {s.get(W + "styleId"): s for s in self._part(by.get("styles"), "style")}
            self._numbering(by.get("numbering"))
            self.notes = {f"{kind}{n.get(W + 'id')}": n for kind in ("footnote", "endnote") for n in self._part(by.get(kind + "s"), kind)}
        except (zipfile.BadZipFile, ET.ParseError, KeyError, RuntimeError, NotImplementedError, zlib.error) as e:
            raise bad("parse_failed", "docx") from e
        if self.body is None:
            raise bad("parse_failed", "docx")
        self.cited: list[str] = []
        self.title = ""

    def _part(self, name: str | None, tag: str):
        el = _xml(self.z, name, self.room) if name else None
        return el.findall(W + tag) if el is not None else []

    def _rels(self, name: str, base: str) -> dict[str, tuple[str, str, bool]]:
        el, out = _xml(self.z, name, self.room), {}
        for r in el if el is not None else ():
            ext, t = r.get("TargetMode") == "External", r.get("Target") or ""
            out[r.get("Id")] = (r.get("Type") or "", t if ext else t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t)), ext)
        return out

    def _numbering(self, name: str | None) -> None:
        el = _xml(self.z, name, self.room) if name else None
        abstract, self.nums, self.count = {}, {}, {}
        if el is None:
            return
        for a in el.findall(W + "abstractNum"):
            abstract[a.get(W + "abstractNumId")] = {_int(x.get(W + "ilvl")): (_val(x, "numFmt", "decimal"), _val(x, "lvlText", ""), _int(_val(x, "start"), 1)) for x in a.findall(W + "lvl")}
        for n in el.findall(W + "num"):
            ref = _val(n, "abstractNumId")
            self.nums[n.get(W + "numId")] = (ref, abstract.get(ref, {}))

    def _style(self, sid: str | None) -> list:
        """样式和它继承的那些，由近到远。"""
        out = []
        while sid in self.styles and len(out) < 12:
            s = self.styles[sid]
            if s in out:
                break
            out.append(s)
            sid = _val(s, "basedOn")
        return out

    def _next(self, num: str, lvl: int) -> tuple[str, str, int]:
        """这一段的编号：(格式, 完整的编号文字, 第几个)。"""
        ref, levels = self.nums.get(num, (None, {}))
        fmt, text, start = levels.get(lvl, ("bullet", "", 1))
        c = self.count.setdefault(ref, {})
        c[lvl] = c.get(lvl, start - 1) + 1
        for k in [k for k in c if k > lvl]:
            del c[k]
        return fmt, re.sub(r"%(\d)", lambda m: str(c.get(int(m[1]) - 1, levels.get(int(m[1]) - 1, ("", "", 1))[2])), text), c[lvl]

    # ── 行内 ──
    def _image(self, rid: str | None) -> dict | None:
        kind, target, ext = self.rels.get(rid, ("", "", True))
        if not target:
            return None
        if ext:
            return {"type": "image", "attrs": {"src": target}} if target.startswith(("http://", "https://")) else None
        base = posixpath.basename(target)
        if posixpath.splitext(base)[1].lower() not in IMG:  # EMF、WMF 之类浏览器显示不了
            return {"type": "paragraph", "content": [{"type": "text", "text": f"[{base}]", "marks": [{"type": "italic"}]}]}
        try:
            self.images[self.prefix + base] = self.z.read(target)
        except KeyError:
            return None
        return {"type": "image", "attrs": {"src": quote(self.prefix + base), "name": base}}

    def _inline(self, el, out: list, blocks: list, marks: list, depth=0) -> None:
        """文字进 out，图片、文本框这类独立的块进 blocks。"""
        if depth > MAX_DEPTH:
            return
        for c in el:
            t = c.tag
            if t == W + "r":
                self._run(c, out, blocks, marks, depth)
            elif t == W + "hyperlink":
                kind, target, ext = self.rels.get(c.get(R + "id"), ("", "", False))
                ok = ext and re.match(r"(https?|mailto|tel):", target, re.I)
                self._inline(c, out, blocks, [*marks, {"type": "link", "attrs": {"href": target}}] if ok else marks, depth + 1)
            elif t == M + "oMathPara":
                blocks += [{"type": "mathBlock", "attrs": {"latex": x}} for m in c.findall(M + "oMath") if (x := _tex(m).strip())]
            elif t == M + "oMath":
                if x := _tex(c).strip():
                    out.append({"type": "mathInline", "attrs": {"latex": x}})
            elif t in (W + "del", W + "moveFrom", W + "pPr", W + "sdtPr", W + "sdtEndPr"):
                continue
            elif t == MC + "AlternateContent":
                self._inline(c.find(MC + "Choice") if c.find(MC + "Choice") is not None else c, out, blocks, marks, depth + 1)
            else:
                self._inline(c, out, blocks, marks, depth + 1)

    def _run(self, r, out: list, blocks: list, outer: list, depth: int) -> None:
        pr = r.find(W + "rPr")
        style = {(_val(s, "name") or "").lower() for s in self._style(_val(pr, "rStyle"))}
        if _on(pr, "vanish"):
            return
        marks = list(outer)
        for tag, mark, named in (("b", "bold", "strong"), ("i", "italic", "emphasis"), ("strike", "strike", ""), ("dstrike", "strike", ""), ("u", "underline", "")):
            if (_on(pr, tag) or named in style) and not any(m["type"] == mark for m in marks) and not (mark == "underline" and any(m["type"] == "link" for m in marks)):
                marks.append({"type": mark})
        if (h := _val(pr, "highlight")) and h != "none":
            marks.append({"type": "highlight", "attrs": {"color": {"green": "green", "cyan": "blue", "blue": "blue", "magenta": "pink", "red": "red", "lightGray": "gray", "darkGray": "gray"}.get(h, "yellow")}})
        table = {"superscript": SUP, "subscript": SUB}.get(_val(pr, "vertAlign"))

        def add(s: str):
            if table and s and all(ord(c) in table for c in s):
                s = s.translate(table)
            if out and out[-1]["type"] == "text" and (out[-1].get("marks") or []) == marks:
                out[-1]["text"] += s
            elif s:
                out.append({"type": "text", "text": s, **({"marks": marks} if marks else {})})

        for c in r:
            t = c.tag
            if t == W + "t":
                add(c.text or "")
            elif t == W + "tab":
                add("\u3000" if out else "")
            elif t == W + "noBreakHyphen":
                add("-")
            elif t == W + "br" and c.get(W + "type") in (None, "textWrapping") or t == W + "cr":
                out.append({"type": "hardBreak"})
            elif t in (W + "footnoteReference", W + "endnoteReference"):
                key = t.removeprefix(W).removesuffix("Reference") + (c.get(W + "id") or "")
                if key in self.notes and key not in self.cited:
                    self.cited.append(key)
                if key in self.cited:
                    add(f"[{self.cited.index(key) + 1}]")
            elif t in (W + "drawing", W + "pict", W + "object", MC + "AlternateContent"):
                box = c.find(MC + "Choice") if t == MC + "AlternateContent" and c.find(MC + "Choice") is not None else c
                texts = [x for b in box.iter(W + "txbxContent") for x in self._blocks(b, depth + 1)]
                blocks += [x for b in box.iter(A + "blip") if (x := self._image(b.get(R + "embed") or b.get(R + "link")))]
                blocks += [x for b in box.iter(V + "imagedata") if (x := self._image(b.get(R + "id")))]
                blocks += texts

    # ── 块 ──
    def _blocks(self, root, depth=0) -> list[dict]:
        out: list[dict] = []
        if depth > MAX_DEPTH:
            return out
        lists: list[tuple[int, dict]] = []  # 正在写的各级列表 (级别, 节点)

        def close():
            lists.clear()

        def visit(parent):
            for el in parent:
                if el.tag == W + "p":
                    self._paragraph(el, out, lists, depth)
                elif el.tag == W + "tbl":
                    close()
                    out.append(self._table(el, depth))
                elif el.tag == W + "sdt":
                    if "Table of Contents" in [x.get(W + "val") for x in el.iter(W + "docPartGallery")]:
                        close()
                        out.append({"type": "toc"})
                    elif el.find(W + "sdtContent") is not None:
                        visit(el.find(W + "sdtContent"))
                elif el.tag in (W + "ins", W + "moveTo", W + "customXml", W + "smartTag"):
                    visit(el)
        visit(root)
        return [n for n in out if n is not None]

    def _paragraph(self, p, out: list, lists: list, depth: int) -> None:
        pr = p.find(W + "pPr")
        chain = self._style(_val(pr, "pStyle") or next((k for k, s in self.styles.items() if s.get(W + "default") == "1" and s.get(W + "type") == "paragraph"), None))
        names = [(_val(s, "name") or "").lower() for s in chain]
        if any(re.match(r"toc \d", n) for n in names):  # 手工目录：换成会自己更新的目录
            if not out or out[-1]["type"] != "toc":
                out.append({"type": "toc"})
            return
        content, blocks = [], []
        self._inline(p, content, blocks, [], depth)
        while content and (content[-1]["type"] == "hardBreak" or content[-1]["type"] == "text" and not content[-1]["text"].strip()):
            content.pop()
        props = [pr, *(s.find(W + "pPr") for s in chain)]
        level = next((_int(n[8:]) for n in names if re.fullmatch(r"heading \d", n)), None) or next((_int(v) + 1 for x in props if (v := _val(x, "outlineLvl")) and v != "9"), None)
        num = next((n for x in props if x is not None and (n := x.find(W + "numPr")) is not None), None)
        nid = _val(num, "numId") if num is not None else None
        lvl = _int(_val(num, "ilvl")) if num is not None else 0
        if num is not None and num.find(W + "ilvl") is None and level:
            lvl = level - 1
        text = "".join(c.get("text", "") for c in content).strip()
        if "title" in names and content and not self.title and not any(n for n in out if n["type"] != "toc"):
            self.title = text
            return
        mark = self._next(nid, lvl) if nid and nid != "0" and nid in self.nums and (content or blocks) else None
        align = next((a for x in props if (a := _val(x, "jc"))), None)
        attrs = {"align": {"center": "center", "right": "right", "end": "right"}[align]} if align in ("center", "right", "end") else {}
        if level and content:
            lists.clear()
            if mark and mark[0] not in ("bullet", "none") and mark[1]:
                content.insert(0, {"type": "text", "text": mark[1].strip() + " "})
            out.append({"type": "heading", "attrs": {"level": min(level, 4), **attrs}, "content": [{**c, **({"marks": [m for m in c["marks"] if m["type"] != "bold"]} if c.get("marks") else {})} for c in content]})
            out += blocks
            return
        if mark and mark[0] != "none" and content:
            self._item(out, lists, lvl, mark, {"type": "paragraph", "content": content}, blocks)
            return
        if not content and not blocks:
            return  # 用来撑间距的空行不要；列表中间的空行也不打断列表
        lists.clear()
        if content:
            quote_ = any(n in ("quote", "intense quote", "block text") for n in names)
            node = {"type": "paragraph", **({"attrs": attrs} if attrs else {}), "content": content}
            if quote_ and out and out[-1]["type"] == "blockquote":
                out[-1]["content"].append(node)
            else:
                out.append({"type": "blockquote", "content": [node]} if quote_ else node)
        out += blocks

    def _item(self, out: list, lists: list, lvl: int, mark: tuple, para: dict, blocks: list) -> None:
        kind = "bulletList" if mark[0] == "bullet" else "orderedList"
        while lists and (lists[-1][0] > lvl or lists[-1][0] == lvl and lists[-1][1]["type"] != kind):
            lists.pop()
        if not lists or lists[-1][0] < lvl:
            node = {"type": kind, **({"attrs": {"start": mark[2]}} if kind == "orderedList" and mark[2] != 1 else {}), "content": []}
            (lists[-1][1]["content"][-1]["content"] if lists else out).append(node)
            lists.append((lvl, node))
        lists[-1][1]["content"].append({"type": "listItem", "content": [para, *blocks]})

    def _table(self, tbl, depth: int) -> dict:
        rows, open_ = [], {}  # open_: 起始列 → 正在往下合并的单元格
        look = tbl.find(f"{W}tblPr/{W}tblLook")
        first = look is not None and (look.get(W + "firstRow") == "1" or int(look.get(W + "val") or "0", 16) & 0x20)
        for tr in [*tbl.findall(W + "tr"), *tbl.findall(f"{W}sdt/{W}sdtContent/{W}tr")]:
            cells, col = [], _int(_val(tr.find(W + "trPr"), "gridBefore"))
            head = not rows and (first or tr.find(f"{W}trPr/{W}tblHeader") is not None)
            for tc in [*tr.findall(W + "tc"), *tr.findall(f"{W}sdt/{W}sdtContent/{W}tc")]:
                pr = tc.find(W + "tcPr")
                span = max(1, min(_int(_val(pr, "gridSpan"), 1), 100))
                merge = pr.find(W + "vMerge") if pr is not None else None
                if merge is not None and merge.get(W + "val") != "restart" and col in open_:
                    open_[col]["attrs"]["rowspan"] = open_[col]["attrs"].get("rowspan", 1) + 1
                    col += span
                    continue
                cell = {"type": "tableHeader" if head else "tableCell", "attrs": {"colspan": span} if span > 1 else {}, "content": [y for x in self._blocks(tc, depth + 1) for y in (_flat(x) if x["type"] == "table" else [x])] or [{"type": "paragraph"}]}
                open_.pop(col, None)
                if merge is not None:
                    open_[col] = cell
                cells.append(cell)
                col += span
            if cells:
                rows.append({"type": "tableRow", "content": cells})
            else:  # 整行都并进了上面：没有自己的格子，把跨行数减回去
                for c in open_.values():
                    c["attrs"]["rowspan"] = max(1, c["attrs"].get("rowspan", 1) - 1)
        return {"type": "table", "content": rows} if rows else {"type": "paragraph"}

    def run(self) -> tuple[str, dict, dict[str, bytes]]:
        out = self._blocks(self.body.find(W + "body"))
        if self.cited:
            out.append({"type": "horizontalRule"})
            for i, key in enumerate(self.cited, 1):  # 脚注里还可能再引用脚注，边走边长
                note = self._blocks(self.notes[key], 1)
                first = note[0] if note and note[0]["type"] == "paragraph" else None
                tag = {"type": "text", "text": f"[{i}] "}
                if first and first["content"][0]["type"] == "text":
                    first["content"][0]["text"] = first["content"][0]["text"].lstrip()
                out += [{**first, "content": [tag, *first["content"]]}, *note[1:]] if first else [{"type": "paragraph", "content": [tag]}, *note]
        return self.title, {"type": "doc", "content": out}, self.images


def parse_docx(data: bytes, prefix: str, room: int) -> tuple[str, dict, dict[str, bytes]]:
    """返回 (标题, 正文, 图片)；图片以 prefix 开头命名，正文里用同样的名字引用。"""
    return _Docx(data, prefix, room).run()
