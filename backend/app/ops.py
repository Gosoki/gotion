"""事务引擎：所有结构化修改都表达为一组操作，整组原子提交。

前端因此可以：先在本地乐观应用 → 批量提交 → 失败整体回滚；并为每一步生成逆操作，实现全局撤销/重做。
"""
import re

from sqlalchemy import and_, delete, func, insert, or_, select, text, update

from . import audit, config, derive, events, fts, merge, serialize, ydoc
from .errors import ApiError, bad, forbidden, not_found
from .models import Activity, DbProperty, DbView, Doc, File, Page, PageLink, Teamspace, User
from .notify import activity, notify
from .perms import CONTENT, EDIT, FULL, MAX_DEPTH, NONE, ROLE_NAMES, VIEW, Access, chunks, descendants_cte
from .sources import moved
from .util import POS_RE, dump_json, new_id, now, pos_between, tz_of, valid_id
from .values import COMPUTED, LIMITABLE, LINK, STORED, OptionPool, clean, convert, to_plain, TYPES

VIEW_TYPES = {"table", "board", "list", "gallery", "calendar", "timeline", "chart", "form", "feed", "map", "dashboard"}
OPTIONISH = {"select", "status", "multi_select"}
MAX_OPS = 5000
TITLE_MAX = 2000


CLONE_MAX = 20_000


def _check_json(v, limit=200_000):
    import json
    if not isinstance(v, dict):
        raise bad("invalid_value", "expected object")
    try:
        size = len(json.dumps(v, ensure_ascii=False, allow_nan=False))
    except ValueError:
        raise bad("invalid_value", "number") from None  # NaN 推给浏览器解析不了
    if size > limit:
        raise bad("too_large")
    return v


def _merge(base: dict | None, patch: dict) -> dict:
    """浅合并；值为 null 表示删除该键。"""
    out = dict(base or {})
    for k, v in _check_json(patch).items():
        if k.startswith("_"):
            continue
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def _locked(q):
    """加行锁读取。会话里若已有旧对象也要用锁到的最新值刷新，否则会拿旧值覆盖别人刚提交的修改。"""
    return q.with_for_update().execution_options(populate_existing=True)


def _limit(typ: str, conf: dict) -> dict:
    """列限制只认这两种，也只能设在存着值的列上。"""
    if conf.get("restrict") and (typ not in LIMITABLE or conf["restrict"] not in ("locked", "hidden")):
        raise bad("invalid_value", "restrict")
    return conf


def _origin(conf: dict | None) -> tuple[str, dict]:
    """公式、汇总列原来是什么类型：转换时记在 config.was 里。没有就当还是计算列。"""
    w = (conf or {}).get("was")
    if not isinstance(w, dict) or w.get("type") not in STORED:
        return "formula", {}
    return w["type"], {**{k: v for k, v in w.items() if k != "type"}, "options": [o for o in w.get("options") or [] if isinstance(o, dict) and isinstance(o.get("id"), str)]}


def _pos(v, fallback):
    return v if isinstance(v, str) and POS_RE.match(v) else fallback()


class Tx:
    def __init__(self, db, workspace_id: str, user_id: str, origin: str | None = None, *, automated: bool = False):
        self.db, self.ws, self.user, self.origin, self.automated = db, workspace_id, user_id, origin, automated
        self.access = Access(db, user_id)
        self._pages: dict[str, Page] = {}
        self._schemas: dict[str, dict[str, DbProperty]] = {}
        self.touched: dict[str, Page] = {}
        self.props: dict[tuple, DbProperty] = {}
        self.views: dict[str, DbView] = {}
        self.deleted_views: list[tuple[str, str]] = []
        self.purged: list[tuple[str, str | None]] = []
        self.erased: list[str | None] = []  # 彻底删除的页面标题，提交时合成一条操作记录
        self.restored: list[str] = []
        self.reload: set[str] = set()
        self.to_index: set[str] = set()
        self.previous: list[dict] = []  # 只有服务端知道的旧值（改类型、删选项），供前端补全撤销
        self._n = 0
        self.triggers: list[tuple] = []
        self._last_pos: dict[str, str | None] = {}
        self.cloned = 0  # 这次提交一共复制出多少页
        self.unassigned: set[str] = set()  # 从人员属性里移走的人：条目规则可能因此收回他们的权限
        self.hidden: list[str] = []
        self.reguard = False  # 改了条目规则或列限制
        self.quiet = False  # 不发「指派给你」的通知
        self.trusted: str | None = None  # 按钮的动作由能改结构的人写好，在它自己的库里不受列限制约束

    # ── 读取 ──
    def prefetch(self, ids) -> None:
        ids = sorted({i for i in ids if valid_id(i)} - self._pages.keys())
        for part in chunks(ids):
            for p in self.db.scalars(_locked(select(Page).where(Page.id.in_(part)).order_by(Page.id))):
                self._pages[p.id] = p
        self.access.preload(ids)

    def page(self, pid, need: int = VIEW) -> Page:
        if not valid_id(pid):
            raise bad("invalid_id")
        p = self._pages.get(pid)
        if p is None:
            p = self.db.scalars(_locked(select(Page).where(Page.id == pid))).first()
            if p is None:
                raise not_found()
            self._pages[pid] = p
        if p.workspace_id != self.ws:
            raise not_found()
        self.access.require(pid, need)
        return p

    def database(self, pid, need: int = VIEW) -> Page:
        p = self.page(pid, need)
        if p.kind != "database":
            raise bad("not_a_database")
        return p

    def schema(self, db_id: str) -> dict[str, DbProperty]:
        if db_id not in self._schemas:
            self._schemas[db_id] = {p.id: p for p in self.db.scalars(select(DbProperty).where(DbProperty.database_id == db_id).order_by(DbProperty.position, DbProperty.id))}
        return self._schemas[db_id]

    def touch(self, p: Page, stamp: bool = True) -> None:
        if stamp:
            p.updated_at, p.updated_by = now(), self.user
        self.touched[p.id] = p

    def _append_pos(self, *where) -> str:
        key = str(where[0].compile(compile_kwargs={"literal_binds": True})) if where else ""
        if key not in self._last_pos:
            self._last_pos[key] = self.db.scalar(select(func.max(Page.position)).where(*where))
        self._last_pos[key] = pos_between(self._last_pos[key], None)
        return self._last_pos[key]

    # ── 执行 ──
    def run(self, ops: list[dict]) -> "Tx":
        if len(ops) > MAX_OPS:
            raise bad("too_many_ops")
        if not config.IS_SQLITE and any(op.get("op") == "page.move" for op in ops):
            # 两人同时把 a 移进 b、把 b 移进 a 会绕成环：同一工作区的移动排队执行
            self.db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:w))"), {"w": f"move:{self.ws}"})
        self.prefetch(i for op in ops for i in (op.get("id"), op.get("parent_id"), op.get("db_id"), op.get("database_id")) if i)
        for self._n, op in enumerate(ops):
            fn = _HANDLERS.get(op.get("op"))
            if fn is None:
                raise bad("unknown_op", str(op.get("op")))
            fn(self, op)
        return self

    def finish(self) -> dict:
        db = self.db
        db.flush()
        if self.triggers and not self.automated:
            from .automations import run_triggers
            run_triggers(self)
            db.flush()
        rows: dict[str, list[Page]] = {}
        many = len(self.to_index) > 100
        if many:
            got = {i: p for i in self.to_index if (p := self._pages.get(i))}
            for part in chunks(self.to_index - got.keys()):
                got |= {p.id: p for p in db.scalars(select(Page).where(Page.id.in_(part)))}
            derive.reindex_many(db, list(got.values()), self.schema)
        for pid in self.to_index:
            p = got.get(pid) if many else self._pages.get(pid) or db.get(Page, pid)
            if p:
                if not many:
                    derive.reindex(db, p, schema=self.schema(p.db_id) if p.db_id else None)
                if p.db_id:
                    rows.setdefault(p.db_id, []).append(p)
        for did, l in rows.items():
            derive.sync_links(db, l, self.schema(did))
        for part in chunks(self.restored):
            derive.emit_links(db, self.ws, set(db.scalars(select(PageLink.target_id).where(PageLink.source_id.in_(part), PageLink.kind != "user"))))
        by_topic: dict[str, dict] = {}
        out: dict = {"pages": [], "props": [], "views": []}

        def bucket(topic):
            return by_topic.setdefault(topic, {"type": "records", "origin": self.origin})

        if self.reguard:
            self.access.invalidate()
            events.emit(db, f"ws:{self.ws}", {"type": "perms"})
        guarded = {p.id for p in self.touched.values() if p.db_id and self.access.guarded(p.db_id)}
        if guarded:  # 条目规则看的是行里的值，刚才可能改过：按新值重算
            self.access.invalidate(guarded)
        if self.unassigned:
            events.emit(db, f"ws:{self.ws}", {"type": "recheck", "users": sorted(self.unassigned)})
        self.access.preload(self.touched)
        for p in self.touched.values():
            rec = serialize.page(p)
            if self.access.role(p.id) >= VIEW:  # 双向关联、自动化可能改到调用者看不见的行
                out["pages"] += self.access.mask([dict(rec)])
                if p.id in guarded:
                    out.setdefault("roles", {})[p.id] = ROLE_NAMES[self.access.role(p.id)]
            elif p.id in guarded:  # 自己把自己移出了可见范围
                self.hidden.append(p.id)
            topics = [bucket(f"db:{p.db_id}" if p.db_id else f"ws:{self.ws}")]
            if len(self.touched) <= 50 or p.id in guarded:
                topics.append(bucket(f"page:{p.id}"))
            for b in topics:
                b.setdefault("pages", []).append(rec)
                if p.id in guarded:
                    b["guard"] = True
                if p.db_id and self.access.secret(p.db_id):
                    b["mask"] = p.db_id
        for p in self.props.values():
            rec, b = serialize.prop(p), bucket(f"db:{p.database_id}")
            if p.id not in self.access.hidden(p.database_id):
                out["props"].append(rec)
            b.setdefault("props", []).append(rec)
            if self.access.secret(p.database_id):
                b["mask"] = p.database_id
        for v in self.views.values():
            rec = serialize.view(v)
            if self.access.role(v.database_id) >= VIEW:  # 合并条目会改到别的表的视图
                out["views"].append(rec)
            bucket(f"db:{v.database_id}").setdefault("views", []).append(rec)
        if self.deleted_views:
            out["deleted_views"] = [v for v, _ in self.deleted_views]
            for v, d in self.deleted_views:
                bucket(f"db:{d}").setdefault("deleted_views", []).append(v)
        if self.erased:
            audit.log(self.db, self.ws, self.user, "page.purge", count=len(self.erased), title=self.erased[0] if len(self.erased) == 1 else None)
        if self.purged:
            out["purged"] = [p for p, _ in self.purged]
            for p, d in self.purged:
                bucket(f"db:{d}" if d else f"ws:{self.ws}").setdefault("purged", []).append(p)
        if self.hidden:
            out["purged"] = [*out.get("purged", []), *self.hidden]
        for d in self.reload:
            events.emit(db, f"db:{d}", {"type": "reload", "database_id": d, "origin": self.origin})
        if self.reload:
            out["reload"] = sorted(self.reload)
        if self.previous:
            out["previous"] = self.previous
        for topic, payload in by_topic.items():
            events.emit(db, topic, payload)
        return out

    # ── 页面 ──
    def page_create(self, op: dict) -> Page:
        db, pid = self.db, op.get("id") or new_id()
        if not valid_id(pid):
            raise bad("invalid_id")
        existing = self._pages.get(pid) or db.get(Page, pid)
        if existing is not None:  # 离线重试：同一操作重复提交视为成功
            if existing.created_by != self.user or existing.workspace_id != self.ws:
                raise ApiError(409, "id_conflict")
            self.touched[pid] = existing
            return existing
        self._free_doc(pid)
        db_id, parent_id = op.get("db_id"), op.get("parent_id")
        ts = owner = None
        num = None
        if db_id:
            host = self.database(db_id, CONTENT)
            parent_id = db_id
            host.num = (host.num or 1) + 1
            num = host.num - 1
        elif parent_id:
            self.page(parent_id, EDIT)
        else:
            ts = op.get("teamspace_id") or None
            self._check_root(ts)
            owner = None if ts else self.user
        if parent_id and self.access.depth(parent_id) >= MAX_DEPTH:
            raise bad("too_deep")
        kind = "database" if op.get("kind") == "database" else "page"
        if db_id and kind == "database":
            raise bad("row_cannot_be_database")
        scope = Page.db_id == db_id if db_id else and_(Page.parent_id == parent_id, Page.db_id.is_(None)) if parent_id else (Page.teamspace_id == ts if ts else Page.owner_id == owner)
        t = now()
        p = Page(id=pid, workspace_id=self.ws, parent_id=parent_id, db_id=db_id, kind=kind, title=str(op.get("title") or "")[:TITLE_MAX].replace("\x00", ""),
                 icon=op.get("icon") or None, cover=op.get("cover") or None, props={}, settings=_merge({}, {k: v for k, v in (op.get("settings") or {}).items() if k != "verified"}),
                 position=_pos(op.get("position"), lambda: self._append_pos(scope)), teamspace_id=ts, owner_id=owner, inherit=True,
                 is_template=bool(op.get("is_template")), num=num if db_id else (1 if kind == "database" else None),
                 created_by=self.user, created_at=t, updated_by=self.user, updated_at=t)
        db.add(p)
        db.flush()
        self._pages[pid] = p
        self.access.invalidate([pid])
        if kind == "database":
            self._init_database(p, op)
        if db_id:
            tpl = op.get("template_id")
            if tpl:
                self._apply_template(p, tpl)
            if op.get("props"):
                self._set_props(p, op["props"], record=False)
            if not p.is_template:
                self.triggers.append(("row_added", p, None))
        content = op.get("content")
        if op.get("markdown") is not None:
            from .markdown_in import parse
            content = parse(str(op["markdown"]))
        if content:
            ydoc.set_state(db, pid, pid, ydoc.from_json(content))
            derive.derive(db, pid, self.user, quiet=True)
        self.touch(p, stamp=False)
        self.to_index.add(pid)
        activity(db, self.ws, pid, self.user, "created", merge_ms=0)
        return p

    def _free_doc(self, pid: str) -> None:
        """同步块的正文也按 id 存在 docs 里：拿它的 id 建页会读到、甚至盖掉别人的内容。"""
        if self.db.get(Doc, pid):
            raise ApiError(409, "id_conflict")

    def _check_root(self, ts: str | None) -> None:
        """能不能在根级（某个团队空间或自己的私人区）放页面。"""
        if self.access.require_member(self.ws) == "guest":
            raise forbidden("guest")
        if ts:
            t = self.db.get(Teamspace, ts)
            if t is None or t.workspace_id != self.ws or self.access.teamspace_role(ts) < EDIT:
                raise forbidden("teamspace")

    def bulk_rows(self, db_id: str, rows: list[tuple[str, dict, str]]) -> list[str]:
        """导入专用：整批插入 (标题, 属性, 位置)。属性必须已清洗，且不含关联、人员、提醒这类有副作用的值。"""
        host, t = self.database(db_id, CONTENT), now()
        common = {"workspace_id": self.ws, "created_at": t}
        first = host.num or 1
        host.num = first + len(rows)
        self.db.flush()
        schema, ids = self.schema(db_id), []
        for i in range(0, len(rows), 1000):
            part = [{**common, "id": new_id(), "parent_id": db_id, "db_id": db_id, "kind": "page", "title": title[:TITLE_MAX].replace("\x00", ""), "props": props, "settings": {},
                     "position": pos, "inherit": True, "is_template": False, "num": first + i + n, "created_by": self.user, "updated_by": self.user, "updated_at": t}
                    for n, (title, props, pos) in enumerate(rows[i:i + 1000])]
            self.db.execute(insert(Page), part)
            ids += [p["id"] for p in part]
            self.db.execute(insert(Activity), [{**common, "id": new_id(), "page_id": p["id"], "db_id": None, "user_id": self.user, "type": "created", "data": {}} for p in part])
            fts.index_new(self.db, self.ws, [(p["id"], p["title"], derive.props_text(p["props"], schema)) for p in part])
        activity(self.db, self.ws, db_id, self.user, "imported", {"count": len(rows)}, merge_ms=0)  # 整张表的记录里只写一条，不逐行刷屏
        self.reload.add(db_id)  # 行数可能很大，不逐行推送，通知前端整体重载
        return ids

    def _init_database(self, p: Page, op: dict) -> None:
        props = op.get("properties") or [{"id": "title", "name": op.get("title_name") or "名称", "type": "title"}]
        if not any(x.get("type") == "title" for x in props):
            props = [{"id": "title", "name": op.get("title_name") or "名称", "type": "title"}, *props]
        last = None
        self._schemas[p.id] = {}
        for x in props:
            last = _pos(x.get("position"), lambda: pos_between(last, None))
            self._add_prop(p.id, {**x, "position": last})
        views = op.get("views")
        if views is None:
            views = [{"name": op.get("view_name") or "表格", "type": "table"}]
        last = None
        for v in views:
            last = _pos(v.get("position"), lambda: pos_between(last, None))
            self._add_view(p.id, {**v, "position": last})

    def _apply_template(self, p: Page, tpl_id: str) -> None:
        tpl = self.page(tpl_id, VIEW)
        if tpl.db_id != p.db_id or not tpl.is_template:
            raise bad("not_a_template")
        p.icon, p.cover = p.icon or tpl.icon, p.cover or tpl.cover
        p.title = p.title or tpl.title
        p.settings = {**(tpl.settings or {}), **(p.settings or {})}
        schema = self.schema(p.db_id)
        self._set_props(p, {k: v for k, v in (tpl.props or {}).items() if k in schema}, record=False, checked=False)
        self.clone_children(tpl, p)

    def page_update(self, op: dict) -> None:
        p = self.page(op.get("id"))
        patch = op.get("set") or {}
        need = CONTENT if p.db_id else EDIT
        self.access.require(p.id, need)
        self.touch(p, stamp=set(patch) != {"position"})  # 仅移动排序不算「编辑过」
        if "title" in patch:
            old, p.title = p.title, str(patch["title"] or "")[:TITLE_MAX].replace("\x00", "")
            if old != p.title:
                self.to_index.add(p.id)
                activity(self.db, self.ws, p.id, self.user, "title", {"title": [old, p.title]})
                if p.db_id:
                    self.triggers.append(("prop_changed", p, {"title": (old, p.title)}))
        for k in ("icon", "cover"):
            if k in patch:
                setattr(p, k, (str(patch[k])[:500] if patch[k] else None))
        if "position" in patch and isinstance(patch["position"], str) and POS_RE.match(patch["position"]):
            p.position = patch["position"]
        if "settings" in patch:
            s = dict(patch["settings"] or {})
            if "verified" in s:
                s["verified"] = self._verify(p, s["verified"])
            if "row_access" in s:
                s["row_access"] = self._row_access(p, s["row_access"])
            p.settings = _merge(p.settings, s)
        if "is_template" in patch:
            if patch["is_template"] and not p.is_template and p.db_id and self.access.limits(p.db_id).keys() & (p.props or {}).keys():
                raise forbidden("locked column")  # 模板里的值会原样套进新条目，不能借它绕过列限制
            p.is_template = bool(patch["is_template"])

    def _row_access(self, p: Page, v) -> dict | None:
        """条目规则属于分享设置：只有能分享的人改得了，改完所有人的可见范围立刻重算。"""
        self.access.require(p.id, FULL)
        if p.kind != "database":
            raise bad("not_a_database")
        self.reguard = True
        if not v:
            return None
        rules, schema = v.get("rules") or [], self.schema(p.id)
        if not isinstance(rules, list) or len(rules) > 20 or any(
                not isinstance(r, dict) or r.get("role") not in ("view", "comment", "content") or not (r.get("by") == "created_by" or r.get("by") in schema and schema[r["by"]].type == "person") for r in rules):
            raise bad("invalid_value", "row_access")
        return {"restrict": bool(v.get("restrict")), "rules": [{"by": r["by"], "role": r["role"]} for r in rules]}

    def _verify(self, p: Page, v) -> dict | None:
        """页面验证：谁、何时、有效到何时，由服务端盖章；到期提醒验证人复核。"""
        self.access.require(p.id, EDIT)
        until = v.get("until") if isinstance(v, dict) else None
        until = int(until) if isinstance(until, (int, float)) else None
        derive.sync_reminders(self.db, p.id, "verify", {f"verify|{self.user}": until} if v and until else {})
        return {"by": self.user, "at": now(), **({"until": until} if until else {})} if v else None

    def page_props(self, op: dict) -> None:
        p = self.page(op.get("id"), CONTENT)
        if not p.db_id:
            raise bad("not_a_row")
        self.touch(p)  # 放在前面：中途查询会触发落库，后标记的话同一行要更新两遍
        self._set_props(p, op.get("set") or {})

    def _set_props(self, p: Page, patch: dict, record: bool = True, checked: bool = True, exact: bool = False) -> None:
        schema = self.schema(p.db_id)
        limits = self.access.limits(p.db_id) if checked and p.db_id != self.trusted else {}
        props, diff = dict(p.props or {}), {}
        for pid, raw in _check_json(patch).items():
            prop = schema.get(pid)
            if prop is None or limits.get(pid) == "hidden":
                raise bad("unknown_property", pid)
            v = clean(prop.type, raw, prop.config)
            old = props.get(pid)
            if old and not exact and prop.type in ("relation", "page_ref") and (prop.config or {}).get("limit") != 1:
                v = self._keep_trashed(old, v or []) or None
            if old == v:
                continue
            if pid in limits:
                raise ApiError(403, "locked_property", prop.name)
            if v is None:
                props.pop(pid, None)
            else:
                props[pid] = v
            diff[pid] = (old, v)
            if prop.type == "relation":
                self._sync_mirror(p, prop, old or [], v or [], checked and p.db_id != self.trusted)
            elif prop.type == "person" and not p.is_template:
                secret = (prop.config or {}).get("restrict") == "hidden"
                for uid in set(v or []) - set(old or []):
                    if self.quiet or secret and pid in Access(self.db, uid).hidden(p.db_id):
                        continue
                    notify(self.db, user_id=uid, workspace_id=self.ws, type="assign", page_id=p.id, actor_id=self.user, data={"title": p.title, "prop": prop.name})
                if self.access.guarded(p.db_id):
                    self.unassigned |= set(old or []) - set(v or [])
            if prop.type in ("date", "person"):
                self._sync_date_reminders(p, props, schema)
        if not diff:
            return
        p.props = props
        self.to_index.add(p.id)
        if record:
            activity(self.db, self.ws, p.id, self.user, "props", {k: [a, b] for k, (a, b) in diff.items()})
            if not p.is_template:
                self.triggers.append(("prop_changed", p, diff))

    def _keep_trashed(self, old: list, new: list) -> list:
        """链接着的条目在回收站里时，格子里看不见它：改这一格不该顺手把它丢掉，恢复以后链接还在。"""
        gone = [i for i in old if i not in new]
        self.prefetch(gone)
        return new + [i for i in gone if (t := self._pages.get(i)) is not None and t.trashed_at]

    def _sync_mirror(self, p: Page, prop: DbProperty, old: list, new: list, checked: bool = True) -> None:
        """双向关联：同步对方那一列。按模板新建、按钮动作写的是能改结构的人配好的值，不受对面的列限制（checked=False）。

        列配置由客户端写入，不能单方面相信：两边互相指认才算一对（对面那列只有能改对面结构的人才设得上）。"""
        cfg = prop.config or {}
        mirror, target_db = cfg.get("mirror_id"), cfg.get("database_id")
        if not mirror or not target_db:
            return
        back = self.schema(target_db).get(mirror)
        if back is None or back.type != "relation" or (back.config or {}).get("database_id") != prop.database_id or (back.config or {}).get("mirror_id") != prop.id:
            return
        added, removed = set(new) - set(old), set(old) - set(new)
        self.prefetch(added | removed)
        single = (back.config or {}).get("limit") == 1
        for tid in added | removed:
            t = self._pages.get(tid)
            if t is None or t.db_id != target_db or t.workspace_id != self.ws or (tid in added and self.access.role(tid) < VIEW):
                continue
            cur = list((t.props or {}).get(mirror) or [])
            if tid in added and p.id not in cur:
                if single and cur:  # 对面只能选一项：归到这边，就从原来那边移走
                    self.prefetch(cur)
                    for o in filter(None, map(self._pages.get, cur)):
                        if checked and self.access.role(o.id) < VIEW:  # 那一条他看不到，不能悄悄把它的关联拿走
                            raise forbidden("taken")
                        left = [x for x in (o.props or {}).get(prop.id) or [] if x != tid]
                        o.props = {**{k: x for k, x in (o.props or {}).items() if k != prop.id}, **({prop.id: left} if left else {})}
                        self.touch(o)
                    cur = []
                cur.append(p.id)
            elif tid in removed and p.id in cur:
                cur.remove(p.id)
            else:
                continue
            if checked and target_db != self.trusted and mirror in self.access.limits(target_db):
                raise ApiError(403, "locked_property", back.name)
            props = dict(t.props or {})
            if cur:
                props[mirror] = cur
            else:
                props.pop(mirror, None)
            t.props = props
            self.touch(t)

    def _sync_date_reminders(self, p: Page, props: dict, schema: dict) -> None:
        if p.is_template:
            return
        people = [u for k, s in schema.items() if s.type == "person" for u in props.get(k) or []] or [self.user]
        from .models import User
        u = self.db.get(User, self.user)
        tz = tz_of(u.settings) if u else 0
        wanted = {}
        for k, s in schema.items():
            v = props.get(k)
            if s.type == "date" and v and v.get("remind"):
                at = derive.reminder_time(v["start"], v["remind"], tz)
                if at:
                    wanted.update({f"p:{k}|{x}": at for x in people})
        self.db.flush()
        derive.sync_reminders(self.db, p.id, "p:", wanted)

    def page_move(self, op: dict) -> None:
        db = self.db
        p = self.page(op.get("id"), EDIT)
        parent_id, db_id, ts = op.get("parent_id"), op.get("db_id"), op.get("teamspace_id")
        old_scope = (p.parent_id, p.db_id, p.teamspace_id, p.owner_id)
        if db_id:
            parent_id = db_id
        if parent_id:
            dest = self.database(db_id, CONTENT) if db_id else self.page(parent_id, EDIT)
            cur, seen = dest.id, set()
            while cur and cur not in seen:
                if cur == p.id:
                    raise bad("move_cycle")
                seen.add(cur)
                n = self.access.node(cur)
                cur = n.parent_id if n else None
            if parent_id != p.parent_id:
                sub = descendants_cte([p.id])
                if len(seen) + 1 + (db.scalar(select(func.max(sub.c.depth))) or 0) > MAX_DEPTH:
                    raise bad("too_deep")
        if db_id and p.kind == "database":
            raise bad("row_cannot_be_database")
        new_scope = (parent_id, db_id, None if parent_id else ts, None if parent_id or ts else (p.owner_id or self.user))
        if new_scope != old_scope:
            if not parent_id:
                self._check_root(ts)
            # 换到别的团队空间或别人的私人区，等于收回原来那些人的访问权：要有完全权限
            was = self.access.root(p.id)
            to = self.access.root(parent_id) if parent_id else None
            if (was.teamspace_id, was.owner_id) != ((to.teamspace_id, to.owner_id) if to else (new_scope[2], new_scope[3])):
                self.access.require(p.id, FULL)
            if db_id != p.db_id:
                old_db = p.db_id
                self._rehome_props(p, old_db, db_id)
                if old_db:
                    self.purged.append((p.id, old_db))  # 通知旧数据库视图移除这一行
                else:
                    self.purged.append((p.id, None))
                p.db_id = db_id
                if db_id:
                    host = self._pages[db_id]
                    host.num = (host.num or 1) + 1
                    p.num = host.num - 1
                else:
                    p.num, p.is_template = None, False
                self.to_index.add(p.id)
            p.parent_id, p.teamspace_id, p.owner_id = parent_id, new_scope[2], new_scope[3]
            db.flush()
            self.access.invalidate()
            if self.access.role(p.id) == NONE:
                raise forbidden("move would lose access")
            events.emit(db, f"ws:{self.ws}", {"type": "perms"})
        scope = Page.db_id == db_id if db_id else and_(Page.parent_id == parent_id, Page.db_id.is_(None)) if parent_id else (Page.teamspace_id == ts if ts else Page.owner_id == p.owner_id)
        p.position = _pos(op.get("position"), lambda: self._append_pos(scope))
        self.touch(p, stamp=new_scope != old_scope)

    def _rehome_props(self, p: Page, old_db: str | None, new_db: str | None) -> None:
        """跨数据库移动时，按「同名同类型」保留属性值。"""
        old_values = dict(p.props or {})
        if not old_values:
            return
        if old_db:
            if self.access.limits(old_db).keys() & old_values.keys():
                raise forbidden("locked column")  # 移走会丢掉这些列的值，等于改了不该他改的内容
            for k, v in old_values.items():  # 解除旧库的双向关联
                s = self.schema(old_db).get(k)
                if s is not None and s.type == "relation":
                    self._sync_mirror(p, s, v, [])
        if not new_db:
            p.props = old_values  # 变回普通页面时先留着原值，移回来还能用
            return
        limits = self.access.limits(new_db)
        out = {}
        if old_db:
            old_schema, new_schema = self.schema(old_db), self.schema(new_db)
            by_name = {(s.name.strip().lower(), s.type): s for s in new_schema.values() if not s.deleted_at}
            for k, v in old_values.items():
                s = old_schema.get(k)
                t = by_name.get((s.name.strip().lower(), s.type)) if s else None
                if t is None or t.type == "relation" or t.id in limits:
                    continue
                if t.type in ("select", "status", "multi_select"):
                    names = {o["id"]: o["name"] for o in (s.config or {}).get("options", [])}
                    ids = {o["name"].lower(): o["id"] for o in (t.config or {}).get("options", [])}
                    mapped = [ids[names[i].lower()] for i in (v if isinstance(v, list) else [v]) if i in names and names[i].lower() in ids]
                    v = (mapped if t.type == "multi_select" else mapped[0]) if mapped else None
                if v is not None:
                    out[t.id] = v
        else:
            schema = self.schema(new_db)
            out = {k: v for k, v in old_values.items() if k in schema and k not in limits}
            for k, v in out.items():  # 移出去时对面解除了关联，移回来要接上
                if schema[k].type == "relation":
                    self._sync_mirror(p, schema[k], [], v)
        p.props = out

    def page_trash(self, op: dict) -> None:
        p = self.page(op.get("id"))
        self.access.require(p.id, CONTENT if p.db_id else EDIT)
        if not p.trashed_at:
            p.trashed_at, p.trashed_by = now(), self.user
            activity(self.db, self.ws, p.id, self.user, "trashed", merge_ms=0)
        self.touch(p, stamp=False)

    def page_archive(self, op: dict) -> None:
        """归档 / 取消归档（on: false）。里面的子页面跟着收起，自己的内容、链接和权限都不变。"""
        p, on = self.page(op.get("id")), op.get("on", True)
        self.access.require(p.id, CONTENT if p.db_id else EDIT)
        if bool(p.archived_at) != bool(on):
            p.archived_at = now() if on else None
            activity(self.db, self.ws, p.id, self.user, "archived" if on else "unarchived", merge_ms=0)
        self.touch(p, stamp=False)

    def page_restore(self, op: dict) -> None:
        p = self.page(op.get("id"), CONTENT)
        if not p.trashed_at:
            self.touch(p, stamp=False)
            return
        if p.parent_id and not p.db_id and self.access.trashed(p.parent_id):
            # 上级还在回收站：放回它原来所属的团队空间 / 私人区的最外层，而不是恢复到看不见的地方
            root = self.access.root(p.parent_id)
            p.parent_id, p.teamspace_id, p.owner_id = None, root.teamspace_id, root.owner_id
        p.trashed_at = p.trashed_by = None
        self.restored.append(p.id)
        self.db.flush()
        self.access.invalidate()
        if self.access.role(p.id) == NONE:
            raise forbidden("restore would lose access")
        activity(self.db, self.ws, p.id, self.user, "restored", merge_ms=0)
        self.touch(p, stamp=False)

    def page_merge(self, op: dict) -> None:
        keep = self.page(op.get("id"), CONTENT)
        for i in self._ids(op):
            merge.merge(self, keep, self.page(i, CONTENT))

    def page_unmerge(self, op: dict) -> None:
        keep = self.page(op.get("id"), CONTENT)
        for i in reversed(self._ids(op)):
            merge.unmerge(self, keep, self.page(i, CONTENT))

    @staticmethod
    def _ids(op: dict) -> list:
        ids = op.get("from")
        if not isinstance(ids, list) or not 0 < len(ids) <= 200:
            raise bad("invalid_value", "from")
        return ids

    def page_purge(self, op: dict) -> None:
        p = self.page(op.get("id"))
        self.access.require(p.id, CONTENT if p.db_id else FULL)
        if not p.trashed_at:
            raise bad("not_in_trash")
        self.erased.append(audit.shared_title(self.db, self.access, p.id))
        purge(self.db, [p.id])
        self.purged.append((p.id, p.db_id))
        self.touched.pop(p.id, None)
        self._pages.pop(p.id, None)

    # ── 复制 ──
    def page_duplicate(self, op: dict) -> None:
        src = self.page(op.get("id"), VIEW)
        if src.db_id:
            self.database(src.db_id, CONTENT)
        nid = op.get("new_id")
        if not valid_id(nid):
            raise bad("invalid_id")
        done = self.db.get(Page, nid)
        if done:  # 离线重试
            if done.created_by != self.user or done.workspace_id != self.ws:
                raise ApiError(409, "id_conflict")
            self.touched[nid] = done
            return
        self._free_doc(nid)
        if src.db_id or (src.parent_id and self.access.role(src.parent_id) >= EDIT):
            dest = dict(parent_id=src.parent_id, db_id=src.db_id, teamspace_id=None, owner_id=None)
        else:  # 放在同一个团队空间；那里不让放就进自己的私人区
            ts = src.teamspace_id if src.teamspace_id and self.access.teamspace_role(src.teamspace_id) >= EDIT else None
            self._check_root(ts)
            dest = dict(parent_id=None, db_id=None, teamspace_id=ts, owner_id=None if ts else self.user)
        self.clone([src], {src.id: nid}, dest, title=op.get("title"), position=op.get("position"))

    def clone_children(self, src: Page, dst: Page) -> None:
        """把 src 的正文与子页面复制到已存在的 dst。"""
        kids = list(self.db.scalars(select(Page).where(Page.parent_id == src.id, Page.db_id.is_(None), Page.trashed_at.is_(None))))
        mapping = {src.id: dst.id}
        if kids:
            self.clone(kids, mapping, dict(parent_id=dst.id, db_id=None, teamspace_id=None, owner_id=None), keep_position=True)
        self._clone_doc(src.id, dst.id, mapping, self._hosts(src.id, mapping))

    def _hosts(self, page_id: str, mapping: dict) -> dict[str, str]:
        """复制正文里「链接视图」块各自的视图集合。"""
        js = ydoc.to_json(ydoc.load_state(self.db, page_id))
        out = {}
        for n in ydoc.walk(js):
            h = (n.get("attrs") or {}).get("hostId") if n.get("type") == "database" else None
            if h:
                out[h] = self._copy_hosted(h, mapping)
        return out

    def _copy_hosted(self, host: str, mapping: dict, widget: bool = False) -> str:
        """把某个宿主（链接视图块、仪表盘组件）名下的视图复制到新的宿主。组件里不会再有仪表盘，不往下找。"""
        nid = new_id()
        for v in list(self.db.scalars(select(DbView).where(DbView.host_id == host))):
            if v.database_id not in mapping and self.access.role(v.database_id) < VIEW:
                continue  # 看不到来源数据库：不在上面留视图，也不把它的配置带出来
            nv = DbView(id=new_id(), database_id=mapping.get(v.database_id, v.database_id), host_id=nid, name=v.name, type=v.type, config=dict(v.config or {}) if widget else self._copy_config(v, mapping), position=v.position, created_by=self.user)
            self.db.add(nv)
            self.views[nv.id] = nv
        return nid

    def _copy_config(self, v: DbView, mapping: dict) -> dict:
        """仪表盘的组件各有自己的视图：副本要用自己的一份，否则改一边会动到另一边。"""
        cfg = dict(v.config or {})
        if v.type != "dashboard":
            return cfg
        ws = [w for w in cfg.get("widgets") or () if isinstance(w, dict) and w.get("id")]
        dbs = {w.get("db") for w in ws}
        cfg["widgets"] = [{**w, "id": self._copy_hosted(w["id"], mapping, True), "db": mapping.get(w.get("db"), w.get("db"))} for w in ws]
        cfg["globals"] = [{**g, "db": mapping.get(g.get("db"), g.get("db"))} for g in cfg.get("globals") or () if isinstance(g, dict) and g.get("db") in dbs]
        return cfg

    def _clone_doc(self, src: str, dst: str, mapping: dict, hosts: dict, file_map: dict | None = None) -> None:
        state = ydoc.load_state(self.db, src)
        if not state:
            return
        js = ydoc.to_json(state)

        def fix(t, a):
            if a.get("pageId") in mapping:
                a["pageId"] = mapping[a["pageId"]]
            if t == "database":
                a["databaseId"] = mapping.get(a.get("databaseId"), a.get("databaseId"))
                if a.get("hostId"):
                    a["hostId"] = hosts.get(a["hostId"], a["hostId"])
            if t == "mention" and a.get("kind") == "page":
                a["id"] = mapping.get(a.get("id"), a.get("id"))
            if file_map is not None and isinstance(a.get("src"), str):
                a["src"] = file_map.get(a["src"], a["src"])
            return a

        ydoc.set_state(self.db, dst, dst, ydoc.from_json(ydoc.map_attrs(js, fix)))
        derive.derive(self.db, dst, self.user, quiet=True)

    def clone(self, roots: list[Page], mapping: dict, dest: dict, *, title: str | None = None, position: str | None = None, keep_position: bool = False, target_ws: str | None = None) -> None:
        """深拷贝若干页面子树，并把内部的互相引用重定向到副本。"""
        db, ws = self.db, target_ws or self.ws
        sub = descendants_cte([r.id for r in roots])
        pages = {p.id: p for p in db.scalars(select(Page).where(Page.id.in_(select(sub.c.id))))}
        self.access.preload(pages)
        keep = {i for i, p in pages.items() if (i in {r.id for r in roots}) or (self.access.role(i) >= VIEW and not self.access.trashed(i))}
        self.cloned += len(keep)
        if self.cloned > max(CLONE_MAX, len(keep)):  # 一次只复制一份再大也行；在同一次提交里反复「复制、挪进去、再复制」会翻倍地长
            raise bad("too_large")
        for i in keep:
            mapping.setdefault(i, new_id())
        root_ids = {r.id for r in roots}
        t = now()
        order = sorted((pages[i] for i in keep), key=lambda p: (p.id not in root_ids, p.created_at))
        dbs = {p.id for p in order if p.kind == "database"}
        schemas = {d: [s for s in db.scalars(select(DbProperty).where(DbProperty.database_id == d, DbProperty.deleted_at.is_(None))) if s.id not in self.access.hidden(d)] for d in dbs}
        out: dict[str, Page] = {}
        twins: list[tuple[Page, DbProperty]] = []
        for p in order:
            is_root = p.id in root_ids
            place = dest if is_root else dict(parent_id=mapping.get(p.parent_id), db_id=mapping.get(p.db_id) if p.db_id else None, teamspace_id=None, owner_id=None)
            if not is_root and place["parent_id"] is None:
                continue
            props = dict(p.props or {})
            if p.db_id:  # 看不到的列不带进副本；在原来的库里再建一条时，改不了的列也不能照抄
                drop = self.access.hidden(p.db_id) if p.db_id in dbs else self.access.limits(p.db_id)
                props = {k: v for k, v in props.items() if k not in drop}
            linky = ("relation", "page_ref", "text")
            rel = {s.id: s.type for s in schemas.get(p.db_id, ()) if s.type in linky} if p.db_id in dbs else {}
            if is_root and p.db_id:
                rel = {k: s.type for k, s in self.schema(p.db_id).items() if s.type in linky}
            for k, kind in rel.items():
                if props.get(k):
                    props[k] = [mapping.get(x, x) for x in props[k]] if kind != "text" else LINK.sub(lambda m: f"[[{mapping.get(m[1], m[1])}]]", props[k])
            pairs = []
            if is_root and p.db_id and p.db_id not in dbs:  # 在原来的表里多一条：双向关联的对面也要登记上
                for s in [s for s in self.schema(p.db_id).values() if s.type == "relation" and props.get(s.id)]:
                    m = self._mirror_of(s, False)
                    if m is not None and ((m.config or {}).get("limit") == 1 or m.id in self.access.limits(m.database_id)):
                        del props[s.id]  # 对面只能归一条（还是归原来那条），或者轮不到这个人改
                    elif m is not None:
                        pairs.append(s)
            num = p.num
            if is_root and p.db_id:
                host = self._pages.get(p.db_id) or db.get(Page, p.db_id)
                host.num = (host.num or 1) + 1
                num = host.num - 1
            n = Page(id=mapping[p.id], workspace_id=ws, kind=p.kind, title=title if is_root and title is not None else p.title, icon=p.icon, cover=p.cover, props=props,
                     settings=moved({k: v for k, v in (p.settings or {}).items() if k != "verified"}, lambda i: mapping.get(i) or (i if ws == self.ws else None)), position=position if is_root and position and POS_RE.match(position) else p.position, inherit=True, is_template=p.is_template and not (is_root and dest.get("db_id") and not p.db_id),
                     num=num, created_by=self.user, created_at=t, updated_by=self.user, updated_at=t, **place)
            db.add(n)
            out[p.id] = n
            self._pages[n.id] = n
            twins += [(n, s) for s in pairs]
        db.flush()
        self.access.invalidate(mapping.values())
        for n, s in twins:
            self._sync_mirror(n, s, [], n.props.get(s.id) or [])
        for d in dbs:
            nd = mapping[d]
            for s in schemas[d]:
                cfg = dict(s.config or {})
                if self.access.outsider(d):
                    cfg.pop("actions", None)  # 按钮动作里可能有 Webhook 地址和密钥，外人查看时就不给，复制也不带
                if cfg.get("target_db") in mapping:  # 汇总自由链接时选定的那张表
                    cfg["target_db"] = mapping[cfg["target_db"]]
                if s.type == "relation":
                    if cfg.get("database_id") in mapping:
                        cfg["database_id"] = mapping[cfg["database_id"]]
                    else:
                        cfg.pop("mirror_id", None)  # 指向副本之外的库：退化成单向，不去改动别人的数据
                db.add(DbProperty(database_id=nd, id=s.id, name=s.name, type=s.type, config=cfg, description=s.description, position=s.position))
            for v in list(db.scalars(select(DbView).where(DbView.database_id == d, DbView.host_id.is_(None)))):
                db.add(DbView(id=new_id(), database_id=nd, host_id=None, name=v.name, type=v.type, config=self._copy_config(v, mapping), position=v.position, created_by=self.user))
        db.flush()
        for old_id, n in out.items():
            fmap = None
            if ws != self.ws:
                used = {f["url"] for v in (n.props or {}).values() if isinstance(v, list) for f in v if isinstance(f, dict) and isinstance(f.get("url"), str)} | {n.cover, n.icon} - {None}
                fmap = self._copy_files(old_id, n.id, ws, used)
            if fmap:
                n.cover, n.icon = fmap.get(n.cover, n.cover), fmap.get(n.icon, n.icon)
                files = [s.id for s in schemas.get(pages[old_id].db_id, ()) if s.type == "files" and n.props.get(s.id)]
                if files:
                    n.props = {**n.props, **{k: [{**f, "url": fmap.get(f.get("url"), f.get("url"))} for f in n.props[k]] for k in files}}
            if db.get(Doc, old_id):
                self._clone_doc(old_id, n.id, mapping, self._hosts(old_id, mapping), fmap)
            self.to_index.add(n.id)
            self.touch(n, stamp=False)

    def _copy_files(self, src_page: str, dst_page: str, ws: str, used: set[str]) -> dict[str, str]:
        """这一页自己的附件，以及格子和封面里用到、上传在别处的（成员本来就看得到工作区的附件；外人只带走这一页的）。"""
        out, ids = {}, {m[1] for u in used if (m := re.match(r"/api/files/([0-9a-f]{32})/", u))}
        where = File.page_id == src_page
        if ids and self.access.member_role(self.ws):
            where = or_(where, and_(File.id.in_(ids), File.workspace_id == self.ws))
        for f in list(self.db.scalars(select(File).where(where))):
            nf = File(id=new_id(), workspace_id=ws, page_id=dst_page, name=f.name, mime=f.mime, size=f.size, sha256=f.sha256, created_by=self.user, created_at=now())
            self.db.add(nf)
            from urllib.parse import quote
            out[f"/api/files/{f.id}/{quote(f.name)}"] = f"/api/files/{nf.id}/{quote(nf.name)}"
        return out

    # ── 数据库结构 ──
    def _add_prop(self, db_id: str, x: dict) -> DbProperty:
        pid, typ = str(x.get("id") or new_id())[:32], x.get("type")
        if typ not in TYPES:
            raise bad("unknown_property_type", str(typ))
        schema = self.schema(db_id)
        if pid in schema:  # 重做「新建属性」：之前撤销时只是标记删除，恢复即可
            if schema[pid].deleted_at:
                schema[pid].deleted_at = None
                self.props[(db_id, pid)] = schema[pid]
                self._relink(schema[pid])
            return schema[pid]
        if typ == "title" and any(s.type == "title" for s in schema.values()):
            raise bad("title_exists")
        last = max((s.position for s in schema.values()), default=None)
        p = DbProperty(database_id=db_id, id=pid, name=(str(x.get("name") or "").strip() or typ)[:200], type=typ, config=_limit(typ, _check_json(x.get("config") or {})),
                       description=x.get("description"), position=_pos(x.get("position"), lambda: pos_between(last, None)))
        self.db.add(p)
        schema[pid] = p
        self.props[(db_id, pid)] = p
        return p

    def prop_create(self, op: dict) -> None:
        d = self.database(op.get("database_id"), EDIT)
        if op.get("type") == "relation":
            self.database((op.get("config") or {}).get("database_id"), VIEW)
        p = self._add_prop(d.id, op)
        if p.type == "relation" and (p.config or {}).get("mirror_id"):
            self._pair(p)
        self.touch(d)

    def _prop(self, op: dict) -> DbProperty:
        d = self.database(op.get("database_id"), EDIT)
        p = self.schema(d.id).get(op.get("id"))
        if p is None:
            raise not_found("property")
        self.props[(d.id, p.id)] = p
        return p

    def prop_update(self, op: dict) -> None:
        p, patch = self._prop(op), op.get("set") or {}
        if "name" in patch and str(patch["name"]).strip():
            p.name = str(patch["name"]).strip()[:200]
        if "description" in patch:
            p.description = (str(patch["description"])[:2000] or None) if patch["description"] else None
        if "position" in patch and POS_RE.match(str(patch["position"])):
            p.position = patch["position"]
        if "config" in patch:
            conf = dict(patch["config"] or {})
            if p.type in OPTIONISH:
                conf.pop("options", None)  # 选项走 prop.options 增量改，整表覆盖会丢掉别人刚加的
            target = conf.get("database_id")
            if p.type == "relation" and target and target != (p.config or {}).get("database_id"):
                self.prop_convert({"database_id": p.database_id, "id": p.id, "type": "relation", "config": _merge(p.config, {"mirror_id": None, **conf})})
                return
            was, pair = (p.config or {}).get("restrict"), (p.config or {}).get("mirror_id")
            p.config = _limit(p.type, _merge(p.config, conf))
            if p.config.get("restrict") != was:
                self._relimit(p, was)
            elif p.config.get("mirror_id") != pair:
                self._pair(p)

    def _pair(self, p: DbProperty) -> None:
        """刚配成双向关联：两边内容相同，按限制更严的那边统一。"""
        m = self._mirror_of(p, False)
        if m is None:
            return
        self._fill_pair(p, m)
        a, b = p.config.get("restrict"), m.config.get("restrict")
        mode = "hidden" if "hidden" in (a, b) else a or b
        if mode and a != b:
            p.config = _merge(p.config, {"restrict": mode})
            self._relimit(p, b)

    def _fill_pair(self, p: DbProperty, m: DbProperty) -> None:
        """之前单向攒下的关联补到对面去。哪一边只能选一项，就只认先遇到的那条。"""
        if p is m:
            return
        self.db.flush()
        sides = {}
        for s in (p, m):
            sides[s.id] = {r.id: r for r in self.db.scalars(_locked(select(Page).where(Page.db_id == s.database_id).order_by(Page.id)))}
        old = {s.id: {i: v for i, r in sides[s.id].items() if (v := (r.props or {}).get(s.id))} for s in (p, m)}
        one, new = {s.id: (s.config or {}).get("limit") == 1 for s in (p, m)}, {p.id: {}, m.id: {}}
        for a, b in dict.fromkeys([*((a, b) for a, v in old[p.id].items() for b in v), *((a, b) for b, v in old[m.id].items() for a in v)]):
            if a not in sides[p.id] or b not in sides[m.id]:
                if a in sides[p.id]:
                    new[p.id].setdefault(a, []).append(b)
                continue
            x, y = new[p.id].setdefault(a, []), new[m.id].setdefault(b, [])
            if not (one[p.id] and x or one[m.id] and y):
                x.append(b)
                y.append(a)
        changed = False
        for s in (p, m):
            for i in old[s.id].keys() | new[s.id].keys():
                v = new[s.id].get(i)
                if (v or None) != old[s.id].get(i):
                    r, changed = sides[s.id][i], True
                    r.props = {**{k: x for k, x in (r.props or {}).items() if k != s.id}, **({s.id: v} if v else {})}
        if changed:
            for s in (p, m):
                self.reload.add(s.database_id)
                self._relink(s)

    def _relimit(self, p: DbProperty, was: str | None) -> None:
        """列限制变了：双向关联的另一边存着同样的内容，一起改；搜索与反向链接重算，所有人重新加载。"""
        mode, m = p.config.get("restrict"), self._mirror_of(p)
        if mode == "hidden" and m is None:
            back = self._mirror_of(p, False)
            if back is not None and (back.config or {}).get("restrict") != "hidden":
                raise ApiError(403, "mirror_forbidden", back.name)  # 只藏一边，从对面那张表照样看得到
        if m:
            m.config = _merge(m.config, {"restrict": mode})
            self.props[(m.database_id, m.id)] = m
        self.reguard = True
        self.db.flush()
        for d in {x.database_id for x in (p, m) if x}:
            self.reload.add(d)
            if "hidden" in (mode, was):
                derive.reindex_db(self.db, d, self.schema(d), {x.id for x in (p, m) if x and x.database_id == d})

    def prop_options(self, op: dict) -> None:
        """增量改选项：upsert 新增或改几个、remove 删几个、order 排序、restore 把值写回各行（撤销删除用）。"""
        p = self._prop(op)
        if p.type not in OPTIONISH:
            raise bad("invalid_value")
        cur = {o["id"]: o for o in (p.config or {}).get("options", [])}
        gone = {i for i in op.get("remove") or [] if i in cur}
        for o in op.get("upsert") or []:
            if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not isinstance(o.get("name", ""), str):
                raise bad("invalid_value")
            cur[o["id"]] = {"name": "", **cur.get(o["id"], {}), **o}
        for i in gone:
            del cur[i]
        rank = {i: n for n, i in enumerate(op.get("order") or [])}
        p.config = _check_json({**(p.config or {}), "options": sorted(cur.values(), key=lambda o: rank.get(o["id"], len(rank)))}, 2_000_000)
        restore = {k: v for k, v in _check_json(op.get("restore") or {}, 20_000_000).items() if v}
        if not gone and not restore:
            return
        lost = {}
        for row in self.db.scalars(_locked(select(Page).where(Page.db_id == p.database_id).order_by(Page.id))):
            v = (row.props or {}).get(p.id)
            nv = [x for x in v if x not in gone] if isinstance(v, list) else None if v in gone else v
            if row.id in restore:
                back = restore[row.id]
                nv = [*back, *(x for x in nv or [] if x not in back)] if isinstance(back, list) else nv or back
                nv = clean(p.type, nv, p.config)
            if (nv or None) == v:
                continue
            if gone:
                lost[row.id] = v
            row.props = {**{k: x for k, x in row.props.items() if k != p.id}, **({p.id: nv} if nv else {})}
            self.reload.add(p.database_id)
        if lost:
            self.previous.append({"index": self._n, "restore": lost})

    def prop_convert(self, op: dict) -> None:
        """改属性类型。返回转换前的配置与值，供前端生成撤销操作。"""
        p, typ = self._prop(op), op.get("type")
        if typ not in TYPES or typ == "title" or p.type == "title":
            raise bad("invalid_conversion")
        old_type, old_config = p.type, dict(p.config or {})
        if old_type == "person" and self.access.guarded(p.database_id):
            self.reguard = True  # 条目规则可能用着这一列
        config = _check_json(op.get("config") or {})
        # 改成公式、汇总时原来的值留着不动，另记下它是什么类型，改回来时才认得
        src, src_config = _origin(old_config) if old_type in COMPUTED else (old_type, old_config)
        if typ in OPTIONISH and src in OPTIONISH and ("options" not in config or old_type in COMPUTED and op.get("values") is None and src_config.get("options")):
            config["options"] = src_config.get("options", [])
        if old_config.get("restrict") == "hidden" and typ not in LIMITABLE:
            raise bad("restricted_conversion", p.name)  # 这种类型设不了隐藏，换过去等于把历史里的旧值公开
        if old_config.get("restrict") and typ in LIMITABLE:  # 换个类型不等于放开限制
            config["restrict"] = old_config["restrict"]
        _limit(typ, config)
        rows = list(self.db.scalars(_locked(select(Page).where(Page.db_id == p.database_id).order_by(Page.id))))
        previous = {r.id: r.props[p.id] for r in rows if p.id in (r.props or {})}
        config.pop("was", None)
        if typ in COMPUTED and src in STORED and previous:
            config["was"] = {"type": src, **{k: src_config[k] for k in ("options", "database_id") if src_config.get(k)}}
        moved = typ == "relation" and config.get("database_id") != old_config.get("database_id")
        if moved and op.get("values") is None:
            self.database(config.get("database_id"), VIEW)
        if op.get("values") is not None:  # 撤销转换：直接写回原值
            restored = _check_json(op["values"], 20_000_000)
            for r in rows:
                props = {k: v for k, v in (r.props or {}).items() if k != p.id}
                if r.id in restored:
                    kind, conf = _origin(config) if typ in COMPUTED else (typ, config)
                    v = clean(kind, restored[r.id], conf) if kind in STORED else None
                    if v is not None:
                        props[p.id] = v
                r.props = props
        elif typ not in COMPUTED:
            users, titles, ubn, tbn = self._name_maps(p.database_id, src, src_config, typ, config, previous)
            tz = tz_of(self.db.scalar(select(User.settings).where(User.id == self.user)))
            there = self._rows_in(config["database_id"], (i for v in previous.values() for i in (v if isinstance(v, list) else LINK.findall(str(v))))) if moved else None
            pool = OptionPool(config) if typ in OPTIONISH else None
            for r in rows:
                if p.id not in (r.props or {}):
                    continue
                nv = convert(src, typ, r.props[p.id], src_config, pool, users, titles, ubn, tbn, tz)
                nv = clean(typ, [i for i in nv if i in there] if there is not None and nv else nv, config)
                props = dict(r.props)
                if nv is None:
                    props.pop(p.id)
                else:
                    props[p.id] = nv
                r.props = props
            if pool:
                config = pool.result()
        p.type, p.config = typ, config
        if typ == "relation" and config.get("mirror_id"):
            self._pair(p)
        if {typ, src} & {"text", "relation", "page_ref"}:
            self.db.flush()
            derive.sync_links(self.db, rows, self.schema(p.database_id))
        self.reload.add(p.database_id)
        # 太大的话撤销时传不回来：明说不能撤销，不能让人以为撤销成功、其实整列空了
        self.previous.append({"index": self._n, "type": old_type, "config": old_config, "values": previous} if len(previous) < 1000 or len(dump_json(previous)) < 20_000_000 else {"index": self._n, "final": True})

    def _rows_in(self, db_id: str, ids) -> set[str]:
        return {i for part in chunks(set(ids)) for i in self.db.scalars(select(Page.id).where(Page.id.in_(part), Page.db_id == db_id))}

    def _name_maps(self, db_id, old_type, old_config, typ, config, previous):
        from .models import Member, User
        users = dict(self.db.execute(select(User.id, User.name).join(Member, Member.user_id == User.id).where(Member.workspace_id == self.ws)).all())
        ubn = {n.lower(): i for i, n in users.items()}
        titles, tbn = {}, {}
        if old_type in ("relation", "page_ref", "text"):
            ids = {x for v in previous.values() for x in (LINK.findall(v) if old_type == "text" else v)}
            for part in chunks(ids):
                self.access.preload(part)
                titles.update({i: t for i, t in self.db.execute(select(Page.id, Page.title).where(Page.id.in_(part))) if self.access.role(i) >= VIEW})
        if typ == "page_ref" and old_type not in ("relation", "page_ref"):
            # 按标题在整个工作区里找；重名时先认同一个库里的，再认最近改过的
            names = {x.strip() for v in previous.values() for x in re.split(r"[,，]", to_plain(old_type, LINK.sub(",", v) if old_type == "text" else v, old_config, users, titles)) if x.strip()}
            for part in chunks(names):
                hits = self.db.execute(select(Page.id, Page.title, Page.db_id).where(Page.workspace_id == self.ws, Page.title.in_(part), Page.trashed_at.is_(None), Page.is_template.is_(False)).order_by(Page.updated_at)).all()
                self.access.preload([h.id for h in hits])
                for h in sorted(hits, key=lambda h: h.db_id == db_id):
                    if self.access.role(h.id) >= VIEW:
                        tbn[h.title.strip().lower()] = h.id
        if typ == "relation" and config.get("database_id"):
            self.database(config["database_id"], VIEW)
            tbn = {t.strip().lower(): i for i, t in self.db.execute(select(Page.id, Page.title).where(Page.db_id == config["database_id"], Page.trashed_at.is_(None))) if t.strip()}
        return users, titles, ubn, tbn

    def _mirror_of(self, p: DbProperty, mine: bool = True) -> DbProperty | None:
        """双向关联的另一边。mine：只在自己也能改那边结构时才给。"""
        cfg = p.config or {}
        if p.type != "relation" or not cfg.get("mirror_id") or not cfg.get("database_id"):
            return None
        if mine and self.access.role(cfg["database_id"]) < EDIT:
            return None
        m = self.schema(cfg["database_id"]).get(cfg["mirror_id"])
        # 互相指认才算一对：一边已经解除的话，删掉这一列不能带走那一列
        return m if m is not None and (m.config or {}).get("mirror_id") == p.id and (m.config or {}).get("database_id") == p.database_id else None

    def prop_delete(self, op: dict) -> None:
        p = self._prop(op)
        if p.type == "title":
            raise bad("cannot_delete_title")
        m = self._mirror_of(p)
        for x in filter(None, (p, m)):
            x.deleted_at = now()
            self.props[(x.database_id, x.id)] = x
        self._relink(p)
        self._recheck_rules(p)

    def prop_restore(self, op: dict) -> None:
        p = self._prop(op)
        m = self._mirror_of(p)
        for x in filter(None, (p, m)):
            x.deleted_at = None
            self.props[(x.database_id, x.id)] = x
        self._relink(p)
        self._recheck_rules(p)

    def _recheck_rules(self, p: DbProperty) -> None:
        if p.type == "person" and self.access.guarded(p.database_id):
            self.reguard = True  # 条目规则可能用着这一列

    def _relink(self, p: DbProperty) -> None:
        """列删掉或恢复后，它里面的链接也跟着失效或恢复。"""
        if p.type in ("text", "relation", "page_ref"):
            self.db.flush()
            derive.sync_links(self.db, list(self.db.scalars(select(Page).where(Page.db_id == p.database_id))), self.schema(p.database_id))

    # ── 视图 ──
    def _add_view(self, db_id: str, x: dict) -> DbView:
        vid = x.get("id") or new_id()
        if not valid_id(vid):
            raise bad("invalid_id")
        if x.get("type") not in VIEW_TYPES:
            raise bad("unknown_view_type", str(x.get("type")))
        existing = self.db.get(DbView, vid)
        if existing:
            if existing.database_id != db_id:
                raise ApiError(409, "id_conflict")
            return existing
        v = DbView(id=vid, database_id=db_id, host_id=x.get("host_id"), name=str(x.get("name") or "")[:200], type=x["type"], config=_check_json(x.get("config") or {}),
                   position=_pos(x.get("position"), lambda: pos_between(self.db.scalar(select(func.max(DbView.position)).where(DbView.database_id == db_id)), None)), created_by=self.user)
        self.db.add(v)
        self.views[vid] = v
        return v

    def view_create(self, op: dict) -> None:
        d = self.database(op.get("database_id"), VIEW if op.get("host_id") else EDIT)
        self._may_publish(d.id, op.get("config"))
        self._add_view(d.id, op)

    def _may_publish(self, db_id: str, config) -> None:
        """公开表单让没登录的人往表里写，还看得到列名：只有能改这张表的人能开，借引用块也不行。"""
        if isinstance(config, dict) and config.get("public"):
            self.access.require(db_id, EDIT)

    def _view(self, op: dict) -> DbView:
        v = self.db.get(DbView, op.get("id")) if valid_id(op.get("id")) else None
        if v is None:
            raise not_found("view")
        # 链接视图属于放置它的页面，创建者无需拥有源数据库的结构编辑权
        self.database(v.database_id, VIEW if v.host_id and v.created_by == self.user else EDIT)
        if v.id not in self.views:  # 上面一步锁住了数据库，等锁期间别人可能刚改过这个视图：换成最新的再合并
            self.db.flush()
            self.db.refresh(v)
        return v

    def view_update(self, op: dict) -> None:
        v, patch = self._view(op), op.get("set") or {}
        if "name" in patch:
            v.name = str(patch["name"] or "")[:200]
        if "type" in patch:
            if patch["type"] not in VIEW_TYPES:
                raise bad("unknown_view_type")
            v.type = patch["type"]
        if "position" in patch and POS_RE.match(str(patch["position"])):
            v.position = patch["position"]
        if "config" in patch:
            self._may_publish(v.database_id, patch["config"])
            v.config = _merge(v.config, patch["config"])
        self.views[v.id] = v

    def view_delete(self, op: dict) -> None:
        v = self._view(op)
        if not v.host_id and (self.db.scalar(select(func.count()).select_from(DbView).where(DbView.database_id == v.database_id, DbView.host_id.is_(None))) or 0) <= 1:
            raise bad("last_view")
        self.db.delete(v)
        self.views.pop(v.id, None)
        self.deleted_views.append((v.id, v.database_id))


_HANDLERS = {
    "page.create": Tx.page_create, "page.update": Tx.page_update, "page.props": Tx.page_props, "page.move": Tx.page_move,
    "page.trash": Tx.page_trash, "page.restore": Tx.page_restore, "page.purge": Tx.page_purge, "page.merge": Tx.page_merge, "page.unmerge": Tx.page_unmerge, "page.archive": Tx.page_archive, "page.duplicate": Tx.page_duplicate,
    "prop.create": Tx.prop_create, "prop.update": Tx.prop_update, "prop.options": Tx.prop_options, "prop.convert": Tx.prop_convert, "prop.delete": Tx.prop_delete, "prop.restore": Tx.prop_restore,
    "view.create": Tx.view_create, "view.update": Tx.view_update, "view.delete": Tx.view_delete,
}


def purge(db, ids: list[str]) -> int:
    """彻底删除若干页面及其全部后代（正文、评论、版本等由外键级联清理）。"""
    found: dict[str, None] = {}
    for part in chunks(ids):
        found.update(dict.fromkeys(db.scalars(select(descendants_cte(part).c.id))))
    all_ids = list(found)
    fts.remove(db, all_ids)
    for part in chunks(all_ids):
        db.execute(update(File).where(File.page_id.in_(part)).values(page_id="purged"))  # 后台任务确认无引用后再删实体
        db.execute(delete(Page).where(Page.id.in_(part)))
    db.expire_all()
    return len(all_ids)


def run_tx(db, workspace_id: str, user_id: str, ops: list[dict], origin: str | None = None) -> dict:
    tx = Tx(db, workspace_id, user_id, origin)
    tx.access.require_member(workspace_id)
    return tx.run(ops).finish()
