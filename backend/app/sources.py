"""合集：一张表的设置里写着还要把哪些表的条目一起放进来。界面在浏览器里合并，脚本接口和 AI 助手在这里合并，规则和前端 store/sources.ts 一致。"""
from types import SimpleNamespace

from sqlalchemy import select

from .models import DbProperty, Page
from .perms import VIEW, Access

CHOICE = ("select", "multi_select", "status")
OWN = ("title", "formula", "rollup", "backlinks", "button", "unique_id", "created_time", "created_by", "updated_time", "updated_by")  # 从条目自己身上来的列，不用对应


def columns(db, a: Access, did: str) -> list[DbProperty]:
    hide = a.hidden(did)
    return [s for s in db.scalars(select(DbProperty).where(DbProperty.database_id == did, DbProperty.deleted_at.is_(None)).order_by(DbProperty.position, DbProperty.id)) if s.id not in hide]


def moved(settings: dict, to) -> dict:
    """复制、导入一张合集之后：合并的表换成 to 给出的新 id，给不出来的去掉。"""
    if not isinstance(settings.get("sources"), list):
        return settings
    out = {**settings, "sources": [{**x, "db": i} for x in settings["sources"] if isinstance(x, dict) and isinstance(x.get("db"), str) and (i := to(x["db"]))]}
    for k in [k for k in out if k.startswith("at:")]:  # 手动排过的位置，键里是条目的 id
        pos = out.pop(k)
        if i := to(k[3:]):
            out[f"at:{i}"] = pos
    if isinstance(new_in := out.pop("new_in", None), str) and (i := to(new_in)):
        out["new_in"] = i
    return out


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def _fits(x, y) -> bool:
    return x.type == y.type and (x.type != "relation" or (x.config or {}).get("database_id") == (y.config or {}).get("database_id"))


class Merged:
    """schema 是合并后的列（选项补上别的表才有的），walk 逐条给出条目：先是自己的，再按顺序是各张表的。"""

    def __init__(self, db, a: Access, did: str):
        self.db, self.a, self.did = db, a, did
        me = db.get(Page, did)
        self.schema = columns(db, a, did)
        self.tables: list[tuple[str, dict, dict, DbProperty | None]] = []
        for src in (me.settings or {}).get("sources") or []:
            other = src.get("db") if isinstance(src, dict) else None
            p = db.get(Page, other) if isinstance(other, str) and other != did else None
            if p is None or p.kind != "database" or p.workspace_id != me.workspace_id or a.role(other) < VIEW or a.trashed(other):
                continue
            theirs, given = columns(db, a, other), src.get("map")
            self.tables.append((other, *self._pair(theirs, given if isinstance(given, dict) else {}), next((s for s in theirs if s.type == "unique_id"), None)))
        self.titles = {i: t for i, t in db.execute(select(Page.id, Page.title).where(Page.id.in_([t[0] for t in self.tables])))} if self.tables else {}

    def _pair(self, theirs: list[DbProperty], given: dict) -> tuple[dict, dict]:
        """返回 {这边的列 id: 那边的列}，{这边的列 id: {那边的选项 id: 这边的}}。"""
        by, cols, options = {s.id: s for s in theirs}, {}, {}
        mine = [s for s in self.schema if s.type not in OWN]

        def take(p, x) -> None:
            if x is not None and _fits(p, x) and p.id not in cols and all(x.id != y.id for y in cols.values()):
                cols[p.id] = x

        for p in mine:
            if given.get(p.id):
                take(p, by.get(str(given[p.id])))
        free = [p for p in mine if p.id not in given]
        for p in free:
            take(p, by.get(p.id))
        for p in free:
            used = {y.id for y in cols.values()}
            take(p, next((x for x in theirs if x.id not in used and _norm(x.name) == _norm(p.name) and _fits(p, x)), None))
        for i, p in enumerate(self.schema):
            x = cols.get(p.id)
            if x is None or p.type not in CHOICE:
                continue
            ours = list((p.config or {}).get("options") or [])
            ids, names, same, extra = {o["id"] for o in ours}, {_norm(o.get("name")): o["id"] for o in ours}, {}, []
            for o in (x.config or {}).get("options") or []:
                if o["id"] in ids:
                    continue
                if hit := names.get(_norm(o.get("name"))):
                    same[o["id"]] = hit
                else:
                    extra.append(o)
                    names[_norm(o.get("name"))] = o["id"]
            options[p.id] = same
            if extra:
                self.schema[i] = SimpleNamespace(id=p.id, database_id=p.database_id, name=p.name, type=p.type, description=p.description, position=p.position, config={**(p.config or {}), "options": ours + extra})
        return cols, options

    def _row(self, r: dict, cols: dict, options: dict, uid: DbProperty | None) -> dict:
        old, props = r.get("props") or {}, {}
        for k, x in cols.items():
            if (v := old.get(x.id)) is not None:
                m = options.get(k) or {}
                props[k] = [m.get(i, i) for i in v] if isinstance(v, list) and m else m.get(v, v) if m and isinstance(v, str) else v
        # 编号照它自己那张表的：那边没有编号列就空着，免得和这边的同号混在一起
        return {**r, "props": props, "num": r.get("num") if uid else None, "prefix": (uid.config or {}).get("prefix") if uid else None}

    def walk(self, after: str | None = None):
        """逐条给出 (条目, 从它之后接着取的位置)。合并进来的条目 db_id 是它原本的表。"""
        from .routers.databases import _rows
        at, cursor = 0, after or None
        if cursor and cursor.startswith("@"):
            n, _, rest = cursor[1:].partition("@")
            at, cursor = int(n) if n.isdigit() else 0, rest or None
        for n, (did, *how) in enumerate([(self.did,), *self.tables]):
            if n < at:
                continue
            while True:
                batch = _rows(self.db, self.a, did, cursor)
                for r in batch["rows"]:
                    if r.get("is_template"):
                        continue
                    yield (self._row(r, *how) if n else r), (f"@{n}@" if n else "") + f"{r['position']}~{r['id']}"
                cursor = batch["cursor"]
                if not cursor:
                    break
