"""Yjs 文档 ↔ ProseMirror JSON。结构与前端 y-tiptap 完全一致，服务端因此能索引、导出、复制、还原历史。"""
import re
from collections.abc import Callable, Iterator

from pycrdt import Doc as YDoc
from pycrdt import XmlElement, XmlFragment, XmlText, get_state, get_update, merge_updates
from sqlalchemy import delete, func, literal, select

from .errors import ApiError
from .models import Doc, DocUpdate
from .util import new_id, now

FIELD = "default"
# 需要稳定 id 的块（块链接、目录、评论定位、拖拽）；与前端 editor/schema.ts 的 ID_TYPES 一致
ID_TYPES = {"paragraph", "heading", "toggle", "bulletList", "orderedList", "taskList", "listItem", "taskItem", "blockquote", "callout", "codeBlock", "horizontalRule", "mathBlock", "image", "video", "audio", "file",
            "embed", "bookmark", "table", "columns", "column", "pageLink", "database", "syncedBlock", "toc", "breadcrumb", "button", "tabs", "tab"}
_HASHED = re.compile(r"^(.+)--[A-Za-z0-9+/=]{8}$")  # y-prosemirror 给可重叠 mark 加的哈希后缀


def _num(v):
    """Yjs 数字到 Python 侧是 float，整数还原成 int。"""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _num(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_num(x) for x in v]
    return v


DEEPEST = 200  # 正文最多嵌套几层。正常写作到不了十层，再深就是故意的，会把递归处理撑爆


def _node_json(el, depth: int = 0) -> list[dict]:
    if isinstance(el, XmlText):
        out = []
        for chunk, attrs in el.diff():
            if not isinstance(chunk, str) or not chunk:
                continue
            node = {"type": "text", "text": chunk}
            if attrs:
                marks = []
                for name, val in attrs.items():
                    m = _HASHED.match(name)
                    mark = {"type": m.group(1) if m else name}
                    if isinstance(val, dict) and val:
                        mark["attrs"] = _num(dict(val))
                    marks.append(mark)
                node["marks"] = marks
            out.append(node)
        return out
    node: dict = {"type": el.tag}
    attrs = {k: _num(v) for k, v in dict(el.attributes).items()}
    if attrs:
        node["attrs"] = attrs
    content = [n for c in el.children for n in _node_json(c, depth + 1)] if depth < DEEPEST else []
    if content:
        node["content"] = content
    return [node]


def _has_text(n: dict) -> bool:
    """代码块的文字不带标记，整块新增时不算原文。"""
    return n["type"] != "codeBlock" and any(c["type"] == "text" or _has_text(c) for c in n.get("content") or ())


def _join(a: dict, b: dict) -> None:
    left, right = a.setdefault("content", []), list(b.get("content") or [])
    if left and right and left[-1]["type"] == right[0]["type"] != "text":
        _join(left[-1], right.pop(0))
    left.extend(right)


def original(n: dict) -> dict:
    """去掉还没被采纳的「建议编辑」，得到原文。约定见前端 editor/suggesting.ts：文字用 sugIns / sugDel 标记，块和行内元件用 sug 属性。"""
    out: list[dict] = []
    for c in n.get("content") or ():
        if c["type"] == "text":
            marks = c.get("marks") or []
            if any(m["type"] == "sugIns" for m in marks):
                continue
            keep = [m for m in marks if m["type"] != "sugDel"]
            c = {k: v for k, v in c.items() if k != "marks"} | ({"marks": keep} if keep else {})
        else:
            tag, c = (c.get("attrs") or {}).get("sug"), original(c)
            if tag:
                c["attrs"] = {k: v for k, v in c["attrs"].items() if k != "sug"}
            if tag and tag.get("t") == "ins":
                if not _has_text(c):
                    continue
                # 回车拆出来的新段里还留着原文：并回上一段
                if out and out[-1]["type"] == c["type"]:
                    _join(out[-1], c)
                    continue
        out.append(c)
    return {k: v for k, v in n.items() if k != "content"} | ({"content": out} if out else {})


def original_state(state: bytes | None) -> bytes | None:
    return from_json(original(to_json(state))) if state and b"sug" in state else state


def to_json(state: bytes | None) -> dict:
    if not state:
        return {"type": "doc", "content": []}
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    d.apply_update(state)
    return {"type": "doc", "content": [n for c in frag.children for n in _node_json(c)]}


def _append(parent, nodes: list[dict]) -> None:
    text: XmlText | None = None
    pos = 0  # 自己累加写到了哪里；每段都重读整段文字的话，长段落会慢成平方级
    for n in nodes:
        if n.get("type") == "text":
            if not n.get("text"):
                continue
            if text is None:
                text, pos = parent.children.append(XmlText()), 0
            attrs = {m["type"]: m.get("attrs") or {} for m in n.get("marks") or []}
            # 不带格式的文字也显式传空属性，否则会继承前一段的格式
            text.insert(pos, n["text"], attrs or None)
            pos += len(n["text"].encode())
            continue
        text = None
        el = parent.children.append(XmlElement(n["type"]))
        for k, v in (n.get("attrs") or {}).items():
            if v is not None:
                el.attributes[k] = v
        if n["type"] in ID_TYPES and not (n.get("attrs") or {}).get("id"):
            el.attributes["id"] = new_id()[-12:]
        if n.get("content"):
            _append(el, n["content"])


def from_json(doc: dict | None) -> bytes:
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    if doc and doc.get("content"):
        with d.transaction():
            _append(frag, doc["content"])
    return d.get_update()


def walk(node: dict) -> Iterator[dict]:
    yield node
    for c in node.get("content") or ():
        yield from walk(c)


def around(node: dict, page_id: str) -> tuple[str, str] | None:
    """正文里第一处链接到 page_id 的地方，同一段里前后写了什么。"""
    if not any(n.get("type") in ("text", "mention") for n in node.get("content") or ()):
        return next((x for c in node.get("content") or () if (x := around(c, page_id))), None)
    parts, at = [], None
    for n in node["content"]:
        a = n.get("attrs") or {}
        if at is None and (n.get("type") == "mention" and a.get("id") == page_id or any(m.get("type") == "link" and f"/p/{page_id}" in str((m.get("attrs") or {}).get("href")) for m in n.get("marks") or ())):
            at = len(parts)
        parts.append(n.get("text") or str(a.get("label") or "") if n.get("type") in ("text", "mention") else " ")
    return None if at is None else ("".join(parts[:at]), "".join(parts[at + 1:]))


def map_attrs(node: dict, fn: Callable[[str, dict], dict]) -> dict:
    """深拷贝并改写每个节点的 attrs。"""
    out = dict(node)
    if node.get("attrs"):
        out["attrs"] = fn(node["type"], dict(node["attrs"]))
    if node.get("content"):
        out["content"] = [map_attrs(c, fn) for c in node["content"]]
    return out


# ── 存取 ─────────────────────────────────────────────────
def load_state(db, doc_id: str) -> bytes | None:
    """快照 + 增量合并成一个 update；无状态，任何进程都能独立算出最新内容。"""
    # 必须一条语句读完：分两次读，中间正好有别的进程把增量并进快照，两边就都读不到那些内容
    both = select(literal(0).label("n"), Doc.state.label("data")).where(Doc.id == doc_id).union_all(select(DocUpdate.id, DocUpdate.data).where(DocUpdate.doc_id == doc_id)).subquery()
    parts = [x for x in db.scalars(select(both.c.data).order_by(both.c.n)) if x]
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else merge_updates(*parts)


def ensure_doc(db, doc_id: str, page_id: str) -> Doc:
    d = db.get(Doc, doc_id)
    if d is None:
        d = Doc(id=doc_id, page_id=page_id, state=None, updated_at=now(), derived_seq=0)
        db.add(d)
        db.flush()
    elif d.page_id != page_id:
        raise ApiError(409, "id_conflict")
    return d


def valid_update(data: bytes) -> bool:
    """坏掉的增量一旦入库，这篇正文就再也合并不出来，所以先在空文档上试一遍。"""
    try:
        d = YDoc()
        frag = d.get(FIELD, type=XmlFragment)
        d.apply_update(data)
    except Exception:
        return False
    if len(data) > DEEPEST * 20:  # 嵌套一层至少占二十来个字节，短的不用查
        level, depth = [frag], 0
        while level := [c for x in level if not isinstance(x, XmlText) for c in x.children]:
            depth += 1
            if depth > DEEPEST:
                return False
    return True


def append_update(db, doc_id: str, data: bytes, user_id: str | None) -> int:
    u = DocUpdate(doc_id=doc_id, data=data, user_id=user_id, created_at=now())
    db.add(u)
    db.flush()
    return u.id


def set_state(db, doc_id: str, page_id: str, state: bytes) -> None:
    """整体写入（新建、复制、导入）。只能用于还没有内容的文档。"""
    d = ensure_doc(db, doc_id, page_id)
    d.state, d.updated_at = state, now()
    db.execute(delete(DocUpdate).where(DocUpdate.doc_id == doc_id))
    db.flush()


def compact(db, doc_id: str, threshold: int = 64) -> None:
    """增量过多时合并进快照。只删除这次读到并已合并的那些 id，并发写入的增量不受影响。"""
    n = db.scalar(select(func.count()).select_from(DocUpdate).where(DocUpdate.doc_id == doc_id)) or 0
    if n < threshold:
        return
    d = db.scalars(select(Doc).where(Doc.id == doc_id).with_for_update().execution_options(populate_existing=True)).first()
    if d is None:
        return
    rows = db.execute(select(DocUpdate.id, DocUpdate.data).where(DocUpdate.doc_id == doc_id).order_by(DocUpdate.id)).all()
    parts = ([d.state] if d.state else []) + [r[1] for r in rows]
    # 走一遍真实文档以触发 GC，比单纯 merge 更小
    y = YDoc()
    y.get(FIELD, type=XmlFragment)
    for p in parts:
        y.apply_update(p)
    d.state = y.get_update()
    for i in range(0, len(rows), 500):
        db.execute(delete(DocUpdate).where(DocUpdate.id.in_([r[0] for r in rows[i:i + 500]])))


def diff(state: bytes | None, state_vector: bytes) -> bytes:
    """客户端缺少的部分。"""
    if not state:
        return b"\x00\x00"
    return get_update(state, state_vector) if state_vector else state


def vector(state: bytes | None) -> bytes:
    return get_state(state) if state else b"\x00"


def replace_content(state: bytes | None, target: dict) -> bytes:
    """生成一个把当前内容整体替换为 target 的增量（历史还原、API 覆写用），在线协作者会实时看到。"""
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    if state:
        d.apply_update(state)
    before = d.get_state()
    with d.transaction():
        n = len(frag.children)
        if n:
            del frag.children[0:n]
        _append(frag, target.get("content") or [])
    return d.get_update(before)


def append_content(state: bytes | None, nodes: list[dict]) -> bytes:
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    if state:
        d.apply_update(state)
    before = d.get_state()
    with d.transaction():
        _append(frag, nodes)
    return d.get_update(before)


def _runs(el: XmlText):
    """逐段给出 (字节起点, 字节终点, 标记)。"""
    at = 0
    for t, attrs in el.diff():
        n = len(t.encode()) if isinstance(t, str) else 1
        yield at, at + n, attrs or {}
        at += n


def relink(state: bytes | None, old: str, new: str, back: bool = False) -> bytes | None:
    """正文里指向 old 的链接改指 new，并在 was 里记下原来的；back=True 时只把当初由 new 改成 old 的改回去。没有可改的返回 None。"""
    if not state or old.encode() not in state:
        return None
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    d.apply_update(state)
    was, hit = f"?was={new}", []

    def visit(parent) -> None:
        for el in parent.children:
            if isinstance(el, XmlText):
                for a, b, attrs in list(_runs(el)):
                    for name, v in attrs.items():
                        href = v.get("href") if name.split("--")[0] == "link" and isinstance(v, dict) else None
                        if href and f"/p/{old}" in href and (not back or was in href):
                            el.format(a, b, {name: {**v, "href": href.replace(f"/p/{old}{was}", f"/p/{new}") if back else re.sub(rf"/p/{old}(\?was=\w+)?", f"/p/{new}?was={old}", href)}})
                            hit.append(1)
                continue
            key = {"mention": "id", "pageLink": "pageId", "syncedBlock": "pageId"}.get(el.tag)
            attrs = dict(el.attributes) if key else {}
            if attrs.get(key) == old and (not back or attrs.get("was") == new):
                el.attributes[key] = new
                if back:
                    del el.attributes["was"]
                else:
                    el.attributes["was"] = old
                hit.append(1)
            visit(el)

    before = d.get_state()
    with d.transaction():
        visit(frag)
    return d.get_update(before) if hit else None


def remove_blocks(state: bytes | None, blocks: list[dict]) -> bytes | None:
    """删掉最外层里和 blocks 一模一样的块；被人改过的留着。"""
    if not state:
        return None
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    d.apply_update(state)
    before, hit = d.get_state(), False
    with d.transaction():
        for i in range(len(frag.children) - 1, -1, -1):
            n = _node_json(frag.children[i])
            if n and n[0] in blocks:
                del frag.children[i]
                hit = True
    return d.get_update(before) if hit else None


_NO_LINK = {"code", "link", "sugIns", "sugDel"}


def link_phrase(state: bytes | None, phrase: re.Pattern, page_id: str) -> bytes | None:
    """把正文里第一处匹配的文字换成页面链接，返回增量；没有可以换的就返回 None。代码、已有链接和未采纳的建议不动。"""
    if not state:
        return None
    d = YDoc()
    frag = d.get(FIELD, type=XmlFragment)
    d.apply_update(state)

    def visit(parent) -> bool:
        for i, el in enumerate(parent.children):
            if not isinstance(el, XmlText):
                if el.tag != "codeBlock" and visit(el):
                    return True
                continue
            runs, at = el.diff(), 0  # 位置按 UTF-8 字节算
            whole = "".join(t for t, _ in runs)
            for n, (t, attrs) in enumerate(runs):
                pos = sum(len(x) for x, _ in runs[:n])
                # 在整段里找，词的边界才判断得准；命中的文字必须落在同一种格式里
                m = None if _NO_LINK & {(h.group(1) if (h := _HASHED.match(k)) else k) for k in attrs or ()} else phrase.search(whole, pos)
                if m and m.end() <= pos + len(t):
                    a, b = m.start() - pos, m.end() - pos
                    rest = [(t[b:], attrs), *runs[n + 1:]]
                    del el[at + len(t[:a].encode()):len(el)]
                    node = parent.children.insert(i + 1, XmlElement("mention"))
                    node.attributes["kind"], node.attributes["id"] = "page", page_id
                    tail, end = parent.children.insert(i + 2, XmlText()), 0
                    for x, f in rest:
                        if x:
                            tail.insert(end, x, f or None)
                            end += len(x.encode())
                    return True
                at += len(t.encode())
        return False

    before = d.get_state()
    with d.transaction():
        found = visit(frag)
    return d.get_update(before) if found else None
