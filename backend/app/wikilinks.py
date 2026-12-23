"""[[标题]] 变成真正的链接：正文、文字格子、导入的文件和 AI 助手共用。

存下来的是对方的 id，所以对方改名、移动都不会断；认不出来的原样留成文字。
"""
import re
from collections.abc import Callable
from urllib.parse import unquote

from sqlalchemy import func, select, update

from . import derive
from .models import Page
from .perms import VIEW, chunks

WIKI = re.compile(r"\[\[([^\[\]|\n]{1,300})(?:\|([^\[\]\n]*))?\]\]")
ID = re.compile(r"[0-9a-f]{32}")
# Notion 导出的 CSV 把关联写成「标题 (网址)」或「标题 (相对路径.md)」，末尾都带对方的 32 位编号
NOTION = re.compile(r"(?<!\s)\s*\((?:https?://(?:www\.|app\.)?notion\.(?:so|com)/[^\s()]*?([0-9a-f]{32})(?:\?[^\s()]*)?|[^\s()]*?([0-9a-f]{32})\.(?:md|html))\)")
_ONLY_LINKS = re.compile(r"\s*\[\[[0-9a-f]{32}\]\](?:[\s,，;；、]*\[\[[0-9a-f]{32}\]\])*\s*")


def linkish(v: str) -> bool:
    return bool(WIKI.search(v) or NOTION.search(v))


def mention(pid: str, label: str | None) -> dict:
    return {"type": "mention", "attrs": {"kind": "page", "id": pid, "label": label or ""}}


class Linker:
    """按标题或编号找页面，只认这个人看得到的。"""

    def __init__(self, db, access, ws_id: str):
        self.db, self.a, self.ws = db, access, ws_id
        self._titles: dict[str, str | None] = {}
        self._named: dict[str, str | None] = {}  # 预先查好的标题 -> 页面
        self.unlinked: dict[str, None] = {}  # 没对上的 [[…]]，按出现的先后

    def titles(self, ids) -> dict[str, str | None]:
        """看不到的页面标题是 None。"""
        for part in chunks({i for i in ids if i not in self._titles}):
            self.a.preload(part)
            found = {i: n for i, n in self.db.execute(select(Page.id, Page.title).where(Page.id.in_(part), Page.workspace_id == self.ws)) if self.a.role(i) >= VIEW and not self.a.trashed(i)}
            self._titles.update({i: found.get(i) for i in part})
        return self._titles

    def find(self, title: str, did: str | None = None) -> str | None:
        """按标题找页面；重名时认最近改过的。did 限定在某张表里。"""
        if did is None and title.strip().lower() in self._named:
            return self._named[title.strip().lower()]
        q = select(Page.id).where(Page.workspace_id == self.ws, func.lower(Page.title) == title.strip().lower(), Page.trashed_at.is_(None), Page.is_template.is_(False)).order_by(Page.updated_at.desc()).limit(50)
        ids = list(self.db.scalars(q.where(Page.db_id == did) if did else q))
        self.a.preload(ids)
        return next((i for i in ids if self.a.role(i) >= VIEW and not self.a.trashed(i)), None)

    def expect(self, names) -> None:
        """成批导入时先把要找的标题一次查好：逐个查，每个都要把标题扫一遍。"""
        names = {n.strip().lower() for n in names} - self._named.keys()
        for part in chunks(names):
            q = select(Page.id, Page.title).where(Page.workspace_id == self.ws, func.lower(Page.title).in_(part), Page.trashed_at.is_(None), Page.is_template.is_(False)).order_by(Page.updated_at.desc())
            rows = self.db.execute(q).all()
            self.titles([i for i, _ in rows])
            self._named.update(dict.fromkeys(part))
            for i, n in rows:
                if self._titles.get(i) is not None and self._named.get(n.strip().lower()) is None:
                    self._named[n.strip().lower()] = i

    def link(self, ref: str) -> str | None:
        m = ID.fullmatch(ref.strip())
        hit = (m[0] if self.titles([m[0]])[m[0]] is not None else None) if m else self.find(ref)
        if hit is None:
            self.unlinked[ref.strip()] = None
        return hit

    @staticmethod
    def key(ref: str) -> str:
        return ref

    def cell(self, s: str) -> str:
        """文字格子：[[标题]] 换成 [[编号]]。"""
        return WIKI.sub(lambda m: f"[[{i}]]" if (i := self.link(m[1])) else m[0], s) if "[[" in s else s

    def refs(self, s: str, did: str | None = None) -> list[str]:
        """链接列的一格：整格是一个标题，或用逗号隔开的几个；写成 [[标题]] 也行。"""
        def one(x: str) -> str | None:
            m = ID.fullmatch(x)
            return self.link(x) if m else self.find(x, did)
        s = WIKI.sub(lambda m: "\n" + m[1] + "\n", s).strip()
        out = []
        for x in [s] if one(s) else filter(None, (x.strip() for x in re.split(r"[,，;；、\n]", s))):
            if hit := one(x):
                out.append(hit)
            else:
                self.unlinked[x] = None
        return list(dict.fromkeys(out))

    def doc(self, js: dict) -> dict:
        """正文：[[…]] 变成会跟着对方改名的链接；[[标题|别的说法]] 保留说法，只加链接。"""
        def swap(nodes: list[dict]) -> list[dict]:
            out: list[dict] = []
            for n in nodes:
                if n.get("content"):
                    n = {**n, "content": n["content"] if n["type"] == "codeBlock" else swap(n["content"])}
                marks = n.get("marks") or []
                if n.get("type") != "text" or any(m["type"] == "code" for m in marks):
                    out.append(n)
                    continue
                href = next((m["attrs"].get("href") or "" for m in marks if m["type"] == "link"), "")
                if m := re.search(r"/p/([0-9a-f]{32})", href):
                    out.append(mention(m[1], n["text"]) if self.titles([m[1]])[m[1]] == n["text"] else n)
                    continue
                at = 0
                for m in WIKI.finditer(n["text"]):
                    if pid := self.link(m[1]):
                        out += [{**n, "text": n["text"][at:m.start()]}] if m.start() > at else []
                        title, said = self.titles([pid])[pid], (m[2] or "").strip()
                        if said and said != title and not ID.fullmatch(m[1].strip()):
                            out.append({**n, "text": said, "marks": [*marks, {"type": "link", "attrs": {"href": f"/p/{pid}"}}]})
                        else:
                            out.append(mention(pid, title))
                        at = m.end()
                out += [{**n, "text": n["text"][at:]}] if n["text"][at:] else []
            return out
        return {**js, "content": swap(js.get("content") or [])}


def connect(tx, did: str, links: Linker, *, fresh: bool = False, ids: list[str] | None = None, by_notion: Callable[[str], str | None] = lambda i: None) -> None:
    """整批导入一张表之后，把格子里写的链接接上。整列都是链接的，新建的表（fresh）里直接变成「链接」列。ids：只看这几行。"""
    def swap(v: str) -> str:
        out, at = "", 0
        for m in NOTION.finditer(v):
            said = v[at:m.start()]
            lead, name = ("", said) if at == 0 else re.match(r"([\s,]*)(.*)", said, re.S).groups()
            pid = by_notion(m[1] or m[2]) or links.link(name)
            title = links.titles([pid])[pid] if pid else None
            # 没对上的只留名字：那个网址或路径离开 Notion 就打不开了
            out += lead + (name if not pid else name[:-len(title)] + f"[[{pid}]]" if title and name.endswith(title) else f"[[{pid}]]")
            at = m.end()
        return links.cell(out + v[at:])

    schema = {k: s for k, s in tx.schema(did).items() if s.type == "text" and not s.deleted_at}
    new: dict[str, dict] = {}
    full: dict[str, bool] = {}  # 列 -> 是不是每一格都只有链接
    rows = [r for w in ([Page.db_id == did] if ids is None else [Page.id.in_(x) for x in chunks(ids)]) for r in tx.db.execute(select(Page.id, Page.props).where(w))]
    texts = [v for _, props in rows for k in schema.keys() & (props or {}).keys() if linkish(v := props[k])]
    if not texts:
        return
    links.expect([links.key(m[1]) for v in texts for m in WIKI.finditer(v)] + [x.strip(" ,") for v in texts for x in NOTION.split(v)[::3]])
    for pid, props in rows:
        for k in schema.keys() & (props or {}).keys():
            v = props[k]
            if linkish(v):
                v = swap(v)
                if v != props[k]:
                    new.setdefault(pid, dict(props))[k] = v
            full[k] = full.get(k, True) and bool(_ONLY_LINKS.fullmatch(v))
    turn = [k for k, ok in full.items() if ok] if fresh else []
    for k in turn:
        schema[k].type, schema[k].config = "page_ref", {}
        tx.props[(did, k)] = schema[k]
    if new:
        tx.db.flush()
        tx.db.execute(update(Page), [{"id": i, "props": {k: list(dict.fromkeys(ID.findall(v))) if k in turn else v for k, v in p.items()}} for i, p in new.items()])
        derive.reindex_rows(tx.db, [r for part in chunks(list(new)) for r in tx.db.execute(derive.ROW.where(Page.id.in_(part)))], tx.schema(did))


def clean_ref(ref: str) -> str:
    """[[文件夹/笔记.md#小节]] → 文件夹/笔记"""
    return re.sub(r"\.md$", "", unquote(ref).split("#")[0].strip().strip("/"), flags=re.I)
