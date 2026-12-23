"""关系图：页面和条目之间谁链接了谁。只含这个人看得到的页面和列。"""
from collections import Counter

from sqlalchemy import or_, select

from .models import DbProperty, Page, PageLink
from .perms import VIEW, Access, chunks
from .util import valid_id

NODES, PAIRS = 1000, 50_000  # 再多就画不清楚，也算不动


def _two_way(db, a: Access, *where) -> dict[str, list[str]]:
    """{表: [双向关联列]}。双向关联两边各有一列、不记在 page_links 里，要从值里读。"""
    out: dict[str, list[str]] = {}
    for p in db.scalars(select(DbProperty).join(Page, Page.id == DbProperty.database_id).where(DbProperty.type == "relation", DbProperty.deleted_at.is_(None), Page.trashed_at.is_(None), *where)):
        if (p.config or {}).get("mirror_id"):
            out.setdefault(p.database_id, []).append(p.id)
    a.preload(out)
    return {d: cols for d, l in out.items() if (cols := [c for c in l if c not in a.hidden(d)])}


def _related(db, cols: dict[str, list[str]], *where) -> set[tuple[str, str]]:
    out = set()
    for did, l in cols.items():
        for sid, props in db.execute(select(Page.id, Page.props).where(Page.db_id == did, Page.trashed_at.is_(None), *where)):
            out |= {(sid, t) for c in l for t in (props or {}).get(c) or [] if valid_id(t)}
            if len(out) > PAIRS:
                return out
    return out


def build(db, a: Access, ws: str, root: str | None, depth: int) -> dict:
    base = select(PageLink.source_id, PageLink.target_id).where(PageLink.kind != "user", PageLink.source_id != PageLink.target_id).distinct()
    info: dict[str, tuple] = {}
    more = False

    def take(pairs: set[tuple[str, str]], extra=()) -> None:
        """从链接最多的开始收，收满就停：后面的不用再逐个查权限。"""
        nonlocal more
        todo = [i for i, _ in Counter([*(i for p in pairs for i in p), *extra]).most_common() if i not in info]
        for part in chunks(todo):
            if len(info) >= NODES:
                more = True
                return
            a.preload(part)
            ok = [i for i in part if a.role(i) >= VIEW and not a.trashed(i) and (i == root or not a.archived(i))]
            rows = {r[0]: tuple(r) for r in db.execute(select(Page.id, Page.title, Page.icon, Page.kind, Page.db_id).where(Page.id.in_(ok), Page.workspace_id == ws, or_(Page.is_template.is_(False), Page.id == root)))}
            for i in ok:
                if i in rows and len(info) < NODES:
                    info[i] = rows.pop(i)
            more = more or any(i in rows for i in ok)

    cols = _two_way(db, a, Page.workspace_id == ws)
    if root:
        pairs: set[tuple[str, str]] = set()
        take(pairs, [root])
        near = {root}
        if info[root][3] == "database":  # 以一张表为中心：从它的每一行出发
            linked = [select(c).where(c == Page.id, PageLink.kind != "user").exists() for c in (PageLink.source_id, PageLink.target_id)]
            rows = set(db.scalars(select(Page.id).where(Page.db_id == root, Page.trashed_at.is_(None), or_(*linked)).limit(NODES))) | {s for s, _ in _related(db, {k: v for k, v in cols.items() if k == root})}
            take(pairs, rows)
            near = set(info)
        for _ in range(depth):
            found: set[tuple[str, str]] = set()
            for part in chunks(near):
                found |= {tuple(r) for r in db.execute(base.where(or_(PageLink.source_id.in_(part), PageLink.target_id.in_(part))).limit(PAIRS))}
                found |= _related(db, {info[i][4]: cols[info[i][4]] for i in part if info[i][4] in cols}, Page.id.in_(part))
            before = set(info)
            take(found)
            pairs |= found
            near = info.keys() - before
            if not near:
                break
    else:
        pairs = {tuple(r) for r in db.execute(base.join(Page, Page.id == PageLink.source_id).where(Page.workspace_id == ws, Page.trashed_at.is_(None)).limit(PAIRS))} | _related(db, cols)
        take(pairs)

    pairs = {p for p in pairs if p[0] in info and p[1] in info and p[0] != p[1]}
    near_by: dict[str, set[str]] = {i: set() for i in info}  # 条数只按看得到的算，不透露还有多少看不到的
    for s, t in pairs:
        near_by[s].add(t)
        near_by[t].add(s)
    keep = [i for i in info if near_by[i] or i == root]
    dbs = {info[i][4] for i in keep if info[i][4]}
    a.preload(dbs)
    names = {i: {"title": n, "icon": ic} for i, n, ic in db.execute(select(Page.id, Page.title, Page.icon).where(Page.id.in_(dbs))) if a.role(i) >= VIEW}
    return {"nodes": [{"id": i, "title": info[i][1] or "", "icon": info[i][2], "kind": info[i][3], "db": info[i][4] if info[i][4] in names else None, "row": bool(info[i][4]), "n": len(near_by[i])} for i in keep],
            "edges": list(pairs), "dbs": names, "more": more}
