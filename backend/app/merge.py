"""把重复的条目合并成一条，以及撤销合并。

合并：空着的属性用另一条的补上，能并存的（多选、人员、链接、文件、文本）合在一起，只能有一个值的以保留的那条为准；
正文、子页面、讨论接到保留的那条下面；原来链接到另一条的地方全部改指过来；最后把另一条放进回收站，它的内容原样留着。
改了什么逐项记在 page_merges 里。撤销时只还原之后没再被人动过的部分，合并后新写的内容不会丢。
"""
import json

from sqlalchemy import Text, and_, cast, func, or_, select, update

from . import derive, events, ydoc
from .errors import bad, forbidden
from .models import DbProperty, DbView, Discussion, Doc, DocUpdate, File, Page, PageLink, PageMerge
from .notify import activity
from .perms import CONTENT, chunks
from .util import new_id, now
from .values import LINK

LINKY = ("text", "relation", "page_ref")
PENDING = 600_000  # 正文最迟多久之内一定整理过（毫秒）
MAX_SOURCES = 5000  # 一次事务里最多改多少个来源


def _union(typ: str, conf: dict, mine, other):
    """两个都有值时怎么合；返回保留的那条应有的值。"""
    if typ in ("multi_select", "person", "relation", "page_ref"):
        return mine if conf.get("limit") == 1 else list(dict.fromkeys([*mine, *other]))
    if typ == "files":
        return [*mine, *(f for f in other if f not in mine)]
    if typ == "text" and other.strip() not in mine:
        return f"{mine}\n{other}"
    return mine


def _swap(typ: str, v, old: str, new: str):
    """一格里对 old 的链接换成 new。"""
    if typ == "text":
        return LINK.sub(lambda m: f"[[{new if m[1] == old else m[1]}]]", v)
    return list(dict.fromkeys(new if i == old else i for i in v))


def _edit_doc(tx, doc_id: str, data: bytes) -> None:
    ydoc.append_update(tx.db, doc_id, data, tx.user)
    events.emit(tx.db, f"doc:{doc_id}", {"type": "doc", "kind": 2, "doc": doc_id, "data": data, "origin": None})


def _sources(tx, pid: str) -> tuple[set[str], set[str]]:
    """(属性里链接到它的条目, 正文里链接到它的页面)。隐藏的列和行模板不在反向链接里，单独找。"""
    db, props, bodies = tx.db, set(), set()
    for s, k in db.execute(select(PageLink.source_id, PageLink.kind).where(PageLink.target_id == pid, PageLink.kind != "user")):
        (props if k == "prop" else bodies).add(s)
    # 刚写下的正文几秒后才整理出反向链接：这些也直接翻一遍
    bodies |= set(db.scalars(select(Doc.page_id).join(DocUpdate, DocUpdate.doc_id == Doc.id).join(Page, Page.id == Doc.page_id).where(
        Page.workspace_id == tx.ws, DocUpdate.created_at > now() - PENDING, DocUpdate.id > func.coalesce(Doc.derived_seq, 0))))
    secret = select(DbProperty.database_id).join(Page, Page.id == DbProperty.database_id).where(Page.workspace_id == tx.ws, DbProperty.type.in_(LINKY), DbProperty.config["restrict"].as_string() == "hidden")
    dbs = set(db.scalars(secret))
    props |= set(db.scalars(select(Page.id).where(Page.workspace_id == tx.ws, or_(Page.db_id.in_(dbs), and_(Page.db_id.is_not(None), Page.is_template.is_(True))), cast(Page.props, Text).contains(pid))))
    return props, bodies


def _move(tx, model, a: str, b: str, ids: list[str] | None = None) -> list[str]:
    """讨论、文件、同步块改挂到另一页。"""
    where = [model.page_id == a, *([model.id.in_(ids)] if ids is not None else [model.id != a])]
    got = list(tx.db.scalars(select(model.id).where(*where)))
    if got:
        tx.db.execute(update(model).where(*where).values(page_id=b).execution_options(synchronize_session="fetch"))
    return got


def _push_talks(tx, ids: list[str], old: str, new: str) -> None:
    from .routers.comments import _push
    for i in ids:
        _push(tx.db, new, i)
        events.emit(tx.db, f"page:{old}", {"type": "discussion", "page_id": old, "id": i, "discussion": None})


def merge(tx, keep: Page, gone: Page) -> None:
    db = tx.db
    if gone.trashed_at and db.scalar(select(PageMerge.id).where(PageMerge.page_id == gone.id, PageMerge.into_id == keep.id).limit(1)):
        tx.touch(keep, stamp=False)  # 断网重试：上次其实已经成功了
        tx.touch(gone, stamp=False)
        return
    if keep.trashed_at or gone.trashed_at or not keep.db_id or keep.db_id != gone.db_id or keep.id == gone.id or keep.is_template or gone.is_template:
        raise bad("cannot_merge")
    for p in (keep, gone):
        tx.access.require(p.id, CONTENT)
    schema, log = tx.schema(keep.db_id), {}
    mine, other = dict(keep.props or {}), dict(gone.props or {})
    limits = tx.access.limits(keep.db_id)
    if any(mine.get(k) != other[k] for k in limits.keys() & other.keys()):
        raise forbidden("locked column")  # 有他看不到或改不了的列：替他决定留哪个值都不对

    patch = {}
    for k, s in schema.items():
        a, b = mine.get(k), other.get(k)
        if s.deleted_at or a is None and b is None:
            continue
        if s.type in LINKY:  # 两条互相链接的，合并后不该链接到自己
            a = a and (_swap("text", a, gone.id, keep.id) if s.type == "text" else [i for i in a if i != gone.id])
            b = b and (_swap("text", b, gone.id, keep.id) if s.type == "text" else [i for i in b if i not in (keep.id, gone.id)])
        v = (a or b) if s.type == "checkbox" else b if a in (None, "", []) else a if b in (None, "", []) else _union(s.type, s.config or {}, a, b)
        v = None if v in ("", []) else v
        if v != mine.get(k):
            patch[k] = v
    log["old"] = {"title": keep.title, "icon": keep.icon, "cover": keep.cover}
    tx.touch(keep)
    keep.title, keep.icon, keep.cover = keep.title or gone.title, keep.icon or gone.icon, keep.cover or gone.cover
    log["new"] = {"title": keep.title, "icon": keep.icon, "cover": keep.cover}
    tx.to_index.add(keep.id)
    log["links"] = {k: other[k] for k, s in tx.schema(keep.db_id).items() if s.type == "relation" and other.get(k) and not s.deleted_at}
    tx.quiet = True  # 人员早就在另一条上了，不再通知一遍
    tx._set_props(keep, patch)
    tx.quiet = False
    log["props"] = {k: [mine.get(k), (keep.props or {}).get(k)] for k in patch}

    # 正文接在后面；子页面、讨论、文件、同步块跟过去
    log["docs"] = _move(tx, Doc, gone.id, keep.id)
    log["files"], log["talks"] = _move(tx, File, gone.id, keep.id), _move(tx, Discussion, gone.id, keep.id)
    log["kids"] = []
    for c in list(db.scalars(select(Page).where(Page.parent_id == gone.id, Page.db_id.is_(None)))):
        c.parent_id = keep.id
        tx.touch(c, stamp=False)
        log["kids"].append(c.id)
    body, had = ydoc.to_json(ydoc.load_state(db, gone.id))["content"], None
    if any(derive.to_text(n).strip() or n["type"] != "paragraph" for n in body):
        hosts = tx._hosts(gone.id, {})
        body = [ydoc.map_attrs(n, lambda t, a: {**a, "hostId": hosts.get(a["hostId"], a["hostId"])} if t == "database" and a.get("hostId") else a) for n in body]
        ydoc.ensure_doc(db, keep.id, keep.id)
        had = len(ydoc.to_json(state := ydoc.load_state(db, keep.id))["content"])
        _edit_doc(tx, keep.id, ydoc.append_content(state, body))
    db.flush()

    # 链接改指过来。和改名一样，是合并的必然结果，所以不要求对每个来源都有编辑权，也不算编辑过它们
    props, bodies = _sources(tx, gone.id)
    if len(props) + len(bodies) > MAX_SOURCES:
        raise bad("too_many_links")
    tx.prefetch(props)
    log["src"] = {}
    for pid in sorted(props - {keep.id, gone.id}):
        p = tx._pages.get(pid)
        if p is None or p.workspace_id != tx.ws or not p.db_id:
            continue
        cur, diff = dict(p.props or {}), {}
        for k, s in tx.schema(p.db_id).items():
            if s.type == "relation" and (s.config or {}).get("mirror_id"):
                continue  # 双向关联由保留的那条那一边带过来
            if s.type in LINKY and cur.get(k) and (v := _swap(s.type, cur[k], gone.id, keep.id)) != cur[k]:
                diff[k], cur[k] = [cur[k], v], v
        if diff:
            p.props, log["src"][pid] = cur, diff
            tx.touch(p, stamp=False)
            tx.to_index.add(pid)
    log["bodies"] = _relink(tx, bodies - {gone.id} | {keep.id}, gone.id, keep.id)
    if had is not None:
        log["blocks"] = ydoc.to_json(ydoc.load_state(db, keep.id))["content"][had:]
    log["views"] = {}
    for v in list(db.scalars(select(DbView).join(Page, Page.id == DbView.database_id).where(Page.workspace_id == tx.ws, cast(DbView.config, Text).contains(gone.id)))):
        old, v.config = v.config, json.loads(json.dumps(v.config).replace(gone.id, keep.id))
        log["views"][v.id] = [old, v.config]
        tx.views[v.id] = v
    _push_talks(tx, log["talks"], gone.id, keep.id)

    gone.trashed_at, gone.trashed_by = now(), tx.user
    tx.touch(gone, stamp=False)
    db.add(PageMerge(id=new_id(), page_id=gone.id, into_id=keep.id, user_id=tx.user, created_at=now(), data=log))
    activity(db, tx.ws, keep.id, tx.user, "merged", {} if tx.access.guarded(keep.db_id) else {"title": gone.title}, merge_ms=0)
    db.flush()
    tx.access.invalidate()


def _relink(tx, pages: set[str], old: str, new: str, back: bool = False) -> list[str]:
    out = []
    for part in chunks(sorted(pages)):
        for did in list(tx.db.scalars(select(Doc.id).where(Doc.page_id.in_(part)))):
            data = ydoc.relink(ydoc.load_state(tx.db, did), old, new, back)
            if data:
                _edit_doc(tx, did, data)
                out.append(did)
    for pid in sorted(set(tx.db.scalars(select(Doc.page_id).where(Doc.id.in_(out)))) | ({new} if not back else {old})):
        if tx.db.get(Doc, pid):
            derive.derive(tx.db, pid, tx.user if pid in (old, new) else None, quiet=True)
    return out


def _give_back(tx, gone: Page, links: dict) -> None:
    """对面只能选一项的关联，合并时归了保留的那条；拆开时还回来。期间又改归别处的不抢。"""
    for k, ids in links.items():
        s = tx.schema(gone.db_id).get(k)
        m = tx._mirror_of(s, False) if s is not None and not s.deleted_at else None
        if m is None or (m.config or {}).get("limit") != 1:
            continue
        have = (gone.props or {}).get(k) or []
        tx.prefetch(ids)
        lost = [i for i in ids if i not in have and (t := tx._pages.get(i)) is not None and not (t.props or {}).get(m.id)]
        if lost:
            tx._set_props(gone, {k: [i for i in ids if i in have or i in lost] + [i for i in have if i not in ids]})


def unmerge(tx, keep: Page, gone: Page) -> None:
    db = tx.db
    m = db.scalars(select(PageMerge).where(PageMerge.page_id == gone.id, PageMerge.into_id == keep.id).order_by(PageMerge.created_at.desc()).limit(1)).first()
    if m is None:
        if gone.trashed_at:
            raise bad("not_merged")
        tx.touch(keep, stamp=False)
        tx.touch(gone, stamp=False)
        return
    for p in (keep, gone):
        tx.access.require(p.id, CONTENT)
    log = m.data
    tx.page_restore({"id": gone.id})
    tx.touch(keep)
    for k, v in log["new"].items():
        if getattr(keep, k) == v:
            setattr(keep, k, log["old"][k])
    tx.to_index |= {keep.id, gone.id}
    tx.quiet = True
    patch = {}
    for k, (a, b) in log["props"].items():
        cur = (keep.props or {}).get(k)
        if cur == b:
            patch[k] = a
        elif isinstance(b, list) and isinstance(cur, list) and all(isinstance(i, str) for i in cur + b):  # 合并之后又改过：只收回合并带来的那几项
            patch[k] = [i for i in cur if i in (a or []) or i not in b]
    tx._set_props(keep, patch, exact=True)
    _give_back(tx, gone, log.get("links") or {})
    tx.quiet = False
    _move(tx, Doc, keep.id, gone.id, log["docs"])
    _move(tx, File, keep.id, gone.id, log["files"])
    talks = _move(tx, Discussion, keep.id, gone.id, log["talks"])
    tx.prefetch([*log["kids"], *log["src"]])
    for i in log["kids"]:
        c = tx._pages.get(i)
        if c and c.parent_id == keep.id:
            c.parent_id = gone.id
            tx.touch(c, stamp=False)
    for i, diff in log["src"].items():
        p = tx._pages.get(i)
        if p is None or not p.db_id:
            continue
        back = {k: a for k, (a, b) in diff.items() if (p.props or {}).get(k) == b and k in tx.schema(p.db_id)}
        if back:
            p.props = {**p.props, **back}
            tx.touch(p, stamp=False)
            tx.to_index.add(i)
    if log.get("blocks") and (data := ydoc.remove_blocks(ydoc.load_state(db, keep.id), log["blocks"])):
        _edit_doc(tx, keep.id, data)
    db.flush()
    owners = set(db.scalars(select(Doc.page_id).where(Doc.id.in_(log["bodies"]))))
    _relink(tx, owners, keep.id, gone.id, back=True)
    for i, (old, new) in log["views"].items():
        v = db.get(DbView, i)
        if v and v.config == new:
            v.config = old
            tx.views[i] = v
    _push_talks(tx, talks, keep.id, gone.id)
    db.delete(m)
    db.flush()
    tx.access.invalidate()
