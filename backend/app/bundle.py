"""Gotion 数据包：把页面、数据库、视图、正文和附件原样装进一个 ZIP，换一台服务器也能照原样搬回来。

包里存的是原来的编号。导入时先给每个编号配一个新的，再把整份 gotion.json 里的旧编号一次换掉，
所以链接、关联、公式、视图、按钮之间的互相引用都不用逐处改写。包是外来的文件：每一项都按普通写入的标准校验，
指向包外、这里又看不到的东西只留下名字。
"""
import json
import re
import zipfile
from pathlib import PurePosixPath

from sqlalchemy import insert, select

from . import derive, files, render, ydoc
from .errors import ApiError, bad
from .models import Automation, DbProperty, DbView, Doc, File, Member, Page, User
from .notify import activity
from .ops import OPTIONISH, TITLE_MAX, VIEW_TYPES, _check_json, _limit, _pos
from .perms import EDIT, MAX_DEPTH, VIEW, Access, chunks, descendants_cte
from .serialize import prop, view
from .sources import moved
from .util import new_id, now, pos_between, valid_id
from .values import COMPUTED, LINK, TYPES, clean

NAME, VERSION = "gotion.json", 1
_ID = re.compile(r"(?<![0-9a-zA-Z])[0-9a-f]{32}(?![0-9a-zA-Z])")
_FILE = re.compile(r"/api/files/([0-9a-f]{32})/")
_NUL = re.compile(r"\\\\|\\u0000")  # JSON 里的空字符，数据库存不进
_KEYS = ("id", "parent_id", "db_id", "kind", "title", "icon", "cover", "position", "is_template", "num", "archived_at", "created_at", "updated_at")


# ── 导出 ─────────────────────────────────────────────────
def write(z: zipfile.ZipFile, db, user_id: str, roots: list[Page], fields=lambda p: []) -> None:
    """fields：单独导出一条条目时，它在原来那张表里的各列（名字, 文字）。"""
    a, ws = Access(db, user_id), roots[0].workspace_id if roots else None
    sub = descendants_cte([r.id for r in roots])
    found = {p.id: p for p in db.scalars(select(Page).where(Page.id.in_(select(sub.c.id))).order_by(Page.position, Page.id))}
    a.preload(list(found))
    kids: dict[str, list[Page]] = {}
    for p in found.values():
        kids.setdefault(p.parent_id, []).append(p)
    pages, todo = {r.id: r for r in roots}, list(roots)
    for p in todo:
        for c in kids.get(p.id, ()):
            if c.id not in pages and a.role(c.id) >= VIEW and not a.trashed(c.id):
                pages[c.id] = c
                todo.append(c)
    dbs = [p.id for p in pages.values() if p.kind == "database"]
    props = {d: [s for s in db.scalars(select(DbProperty).where(DbProperty.database_id == d, DbProperty.deleted_at.is_(None)).order_by(DbProperty.position)) if s.id not in a.hidden(d)] for d in dbs}
    shown = {d: {s.id for s in l} for d, l in props.items()}

    docs: dict[str, dict] = {}
    for part in chunks(list(pages)):
        for did, pid in db.execute(select(Doc.id, Doc.page_id).where(Doc.page_id.in_(part))).all():
            docs[did] = {"page": pid, "content": ydoc.original(ydoc.to_json(ydoc.load_state(db, did))).get("content") or []}
    views = [v for part in chunks(dbs) for v in db.scalars(select(DbView).where(DbView.database_id.in_(part), DbView.host_id.is_(None)))]
    hosts = {h for d in docs.values() for n in ydoc.walk(d) if n.get("type") == "database" and (h := (n.get("attrs") or {}).get("hostId"))}
    for _ in range(2):  # 第二遍：链接视图里的仪表盘，它的组件各有自己的视图
        hosts |= {w["id"] for v in views if v.type == "dashboard" for w in (v.config or {}).get("widgets") or () if isinstance(w, dict) and w.get("id")}
        have = {v.id for v in views}
        views += [v for part in chunks(hosts) for v in db.scalars(select(DbView).where(DbView.host_id.in_(part))) if v.id not in have and a.role(v.database_id) >= VIEW]
    data = {
        "format": "gotion", "version": VERSION, "exported_at": now(), "workspace_id": ws,
        "pages": [{**{k: v for k in _KEYS if (v := getattr(p, k)) not in (None, "", False)}, "settings": {k: v for k, v in (p.settings or {}).items() if k != "verified" and not k.startswith("_")},
                   **({"props": {k: v for k, v in (p.props or {}).items() if k in shown[p.db_id]}} if p.db_id in shown else {})} for p in pages.values()],
        "props": [prop(s) for l in props.values() for s in l],
        "views": [view(v) for v in views],
        "docs": docs,
        "fields": {r.id: l for r in roots if r.db_id and (l := fields(r))},
        "automations": [{"database_id": x.database_id, "name": x.name, "trigger": {k: v for k, v in (x.trigger or {}).items() if k != "secret"}, "actions": x.actions}
                        for d in dbs if a.role(d) >= EDIT for x in db.scalars(select(Automation).where(Automation.database_id == d).order_by(Automation.created_at))],
    }
    # 正文里的同步块可能取自包外的页面：内容也带上，搬到别处时原地展开
    away = {i for d in docs.values() for n in ydoc.walk(d) if n.get("type") == "syncedBlock" and valid_id(i := (n.get("attrs") or {}).get("docId")) and i not in docs}
    data["synced"] = {d.id: ydoc.original(ydoc.to_json(ydoc.load_state(db, d.id))).get("content") or [] for i in away if (d := db.get(Doc, i)) and a.role(d.page_id) >= VIEW}
    text = json.dumps(data, ensure_ascii=False)
    rest = set(_ID.findall(text)) - pages.keys()
    titles, people = {}, {}
    for part in chunks(rest):
        a.preload(part)
        titles |= {i: t for i, t in db.execute(select(Page.id, Page.title).where(Page.id.in_(part), Page.workspace_id == ws)) if a.role(i) >= VIEW}
        people |= {i: {"name": n, "email": e} for i, n, e in db.execute(select(User.id, User.name, User.email).join(Member, Member.user_id == User.id).where(User.id.in_(part), Member.workspace_id == ws))}
    if a.member_role(ws) in (None, "guest"):  # 访客看不到成员的邮箱
        people = {i: {"name": x["name"]} for i, x in people.items()}
    # 附件记在放着它的页面名下；同一个附件用在几处时，优先原来那一页
    at: dict[str, str] = {}
    for pid, blob in [(p["id"], p) for p in data["pages"]] + [(d["page"], d["content"]) for d in docs.values()] + [(roots[0].id, data["synced"])] * bool(roots):
        for fid in _FILE.findall(json.dumps(blob)):
            at.setdefault(fid, pid)
    stored = {}
    for part in chunks(at):
        for f in db.scalars(select(File).where(File.id.in_(part), File.workspace_id == ws)):
            if files.blob_path(f.sha256).exists() and (a.member_role(ws) is not None or f.page_id and a.role(f.page_id) >= VIEW):
                stored[f.id] = {"name": f.name, "mime": f.mime, "page": f.page_id if f.page_id in pages else at[f.id]}
                z.write(files.blob_path(f.sha256), f"assets/{f.id}/{render.slug_name(f.name, 'file')}")
    z.writestr(NAME, json.dumps({**data, "titles": titles, "people": people, "files": stored}, ensure_ascii=False))


# ── 导入 ─────────────────────────────────────────────────
def find(entries: dict[str, bytes]) -> list[tuple[str, dict]]:
    """这批文件里的数据包：[(所在文件夹, 内容)]。"""
    out = []
    for n in [n for n in entries if PurePosixPath(n).name == NAME and not n.startswith("__MACOSX")]:
        try:
            data = json.loads(entries[n], parse_constant=lambda _: None)
            # 落单的代理项（半个表情）和空字符，数据库和正文引擎都不收
            data = json.loads(_NUL.sub(lambda m: "" if m[0][1] == "u" else m[0], json.dumps(data, ensure_ascii=False)).encode("utf-8", "replace"))
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict) and data.get("format") == "gotion":
            if not isinstance(data.get("version"), int) or data["version"] > VERSION:
                raise bad("bundle_too_new")
            out.append((n[: -len(NAME)], data))
    return out


class Loader:
    def __init__(self, tx, data: dict, blobs: dict[str, bytes], limit: int):
        self.tx, self.db, self.limit = tx, tx.db, limit
        self.lost: dict[str, None] = {}  # 这里没有账号的人
        self.pages: list[str] = []
        people = data.get("people") or {}
        old = {x["id"] for k in ("pages", "views") for x in data[k]} | set(data.get("docs") or {}) | {x["host_id"] for x in data["views"] if x.get("host_id")}
        self.files = {i: b for i, b in blobs.items() if i in (data.get("files") or {})}
        self.map = {i: new_id() for i in {*old, *self.files} if valid_id(i)}
        members = {i: (e or "").lower() for i, e in self.db.execute(select(User.id, User.email).join(Member, Member.user_id == User.id).where(Member.workspace_id == tx.ws))}
        by_mail = {e: i for i, e in members.items() if e}
        self.members = set(members)
        self.names = {i: str(x.get("name") or "") for i, x in people.items()}
        for i, x in people.items():
            if i not in members and (hit := by_mail.get(str(x.get("email") or "").lower())):
                self.map[i] = hit
        self.meta = data.get("files") or {}
        self.d = json.loads(_ID.sub(lambda m: self.map.get(m[0], m[0]), json.dumps({k: v for k, v in data.items() if k not in ("files", "people")}, ensure_ascii=False)))
        self.names |= {self.map[i]: n for i, n in list(self.names.items()) if i in self.map}
        self.titles = {i: str(t) for i, t in (self.d.get("titles") or {}).items()}
        self.new: dict[str, dict] = {}
        self.seen: dict[str, bool] = {}

    def ok(self, pid) -> bool:
        """链接的对方在不在：包里的，或这个工作区里看得到的。"""
        if pid in self.new:
            return True
        if not valid_id(pid):
            return False
        if pid not in self.seen:
            n = self.tx.access.node(pid)
            self.seen[pid] = bool(n) and n.workspace_id == self.tx.ws and self.tx.access.role(pid) >= VIEW
        return self.seen[pid]

    def person(self, uid) -> bool:
        if uid in self.members:
            return True
        if n := self.names.get(uid):
            self.lost[n] = None
        return False

    def run(self, place: dict) -> list[str]:
        kids: dict[str | None, list[dict]] = {}
        every = {p["id"]: p for p in self.d["pages"] if valid_id(p.get("id"))}
        for p in every.values():
            kids.setdefault(p.get("parent_id") if p.get("parent_id") in every else None, []).append(p)
        base = self.tx.access.depth(place["parent_id"]) if place.get("parent_id") else 0
        level = roots = kids.get(None, [])
        while level:  # 从根往下走，转圈的、够不着的自然落下
            base += 1
            if base > MAX_DEPTH:
                raise bad("too_deep")
            self.new |= {p["id"]: p for p in level}
            level = [c for p in level for c in kids.get(p["id"], ())]
        self.tx.access.preload([i for i in set(_ID.findall(json.dumps(self.d))) if i not in self.new])
        self._schemas()
        self._insert(roots, place)
        for did, l in self.props.items():
            self.db.add_all(DbProperty(database_id=did, **s) for s in l.values())
        self.db.flush()
        self._views()
        self._store()
        self._docs()
        self._after()
        return [p["id"] for p in roots]

    def _schemas(self) -> None:
        self.props: dict[str, dict[str, dict]] = {i: {} for i, p in self.new.items() if p.get("kind") == "database" and not p.get("db_id")}
        self.flat: set[tuple[str, str]] = set()  # 关联的表没带过来：这一列改存文字
        last: dict[str, str | None] = {}
        for s in self.d["props"]:
            did, pid, typ = s.get("database_id"), s.get("id"), s.get("type")
            if did not in self.props or typ not in TYPES or not isinstance(pid, str) or not 0 < len(pid) <= 32 or typ == "title" and any(x["type"] == "title" for x in self.props[did].values()):
                continue
            cfg = _limit(typ, dict(_check_json(s.get("config") or {}, 2_000_000)))
            if typ in OPTIONISH:
                cfg["options"] = [o for o in cfg.get("options") or [] if isinstance(o, dict) and isinstance(o.get("id"), str) and isinstance(o.get("name", ""), str)]
            if typ == "relation" and not self.ok(cfg.get("database_id")):
                typ, cfg = "text", {k: v for k, v in cfg.items() if k == "restrict"}
                self.flat.add((did, pid))
            last[did] = _pos(s.get("position"), lambda: pos_between(last.get(did), None))
            self.props[did][pid] = {"id": pid, "name": (str(s.get("name") or "").strip() or typ)[:200], "type": typ, "config": cfg, "description": str(s["description"])[:2000] if s.get("description") else None, "position": last[did]}
        for did, l in self.props.items():
            if not any(s["type"] == "title" for s in l.values()):
                l["title"] = {"id": "title", "name": "Name", "type": "title", "config": {}, "description": None, "position": pos_between(None, min((s["position"] for s in l.values()), default=None))}
            for s in l.values():  # 双向关联要两边都在包里、互相指着才算
                if m := s["type"] == "relation" and s["config"].get("mirror_id"):
                    back = self.props.get(s["config"]["database_id"], {}).get(m)
                    if not back or back["type"] != "relation" or back["config"].get("mirror_id") != s["id"] or back["config"].get("database_id") != did:
                        s["config"].pop("mirror_id")

    def _values(self, p: dict) -> dict:
        out, schema = {}, self.props[p["db_id"]]
        for k, v in (p.get("props") or {}).items():
            s = schema.get(k)
            if s is None or s["type"] in COMPUTED or not v and v != 0:
                continue
            if (p["db_id"], k) in self.flat:
                v = ", ".join(filter(None, (self.titles.get(i) for i in v))) if isinstance(v, list) else None
            elif s["type"] in ("relation", "page_ref"):
                v = [i for i in v if self.ok(i)]
            elif s["type"] == "person":
                v = [i for i in v if self.person(i)]
            elif s["type"] == "text":
                v = LINK.sub(lambda m: m[0] if self.ok(m[1]) else self.titles.get(m[1], ""), str(v))
            try:
                v = clean(s["type"], v, s["config"])
            except ApiError:
                continue
            if v is not None:
                out[k] = v
        return out

    def _insert(self, roots: list[dict], place: dict) -> None:
        t, rows = now(), []
        when = lambda v: min(int(v), t) if isinstance(v, (int, float)) and v > 0 else t  # noqa: E731
        short = lambda v: v if isinstance(v, str) and 0 < len(v) <= 500 else None  # noqa: E731
        count: dict[str, int] = {}
        for i, p in self.new.items():
            did = p.get("db_id") if p.get("db_id") in self.props else None
            num = p["num"] if isinstance(p.get("num"), int) and 0 < p["num"] < 2**31 else None
            settings = moved({k: v for k, v in _check_json(p.get("settings") or {}).items() if k not in ("verified", "row_access") and not k.startswith("_")}, lambda x: x if self.ok(x) else None)
            row = {"id": i, "workspace_id": self.tx.ws, "parent_id": did or p.get("parent_id"), "db_id": did, "kind": "database" if i in self.props else "page", "title": str(p.get("title") or "")[:TITLE_MAX].replace("\x00", ""),
                   "icon": short(p.get("icon")), "cover": short(p.get("cover")), "props": self._values(p) if did else {}, "settings": settings, "position": _pos(p.get("position"), lambda: "V"), "inherit": True,
                   "is_template": bool(p.get("is_template")), "num": num or (1 if did or i in self.props else None), "archived_at": when(p["archived_at"]) if p.get("archived_at") else None,
                   "created_by": self.tx.user, "created_at": when(p.get("created_at")), "updated_by": self.tx.user, "updated_at": when(p.get("updated_at"))}
            if did:
                count[did] = max(count.get(did, 0), row["num"])
            rows.append(row)
        top = {p["id"] for p in roots}
        for r in rows:
            if r["kind"] == "database":
                r["num"] = max(r["num"], count.get(r["id"], 0) + 1)
        for r in [r for r in rows if r["id"] in top]:  # 根页面走普通的新建：放得下、有没有权限都由它判断
            p = self.tx.page_create({"id": r["id"], "title": r["title"], **place})
            for k in ("kind", "icon", "cover", "settings", "is_template", "num", "created_at", "updated_at"):
                setattr(p, k, r[k])
        self.db.flush()
        for part in chunks([r for r in rows if r["id"] not in top], 1000):
            self.db.execute(insert(Page), part)
        self.pages = [r["id"] for r in rows]
        self.sizes: dict[str, int] = {}
        for r in rows:
            if r["db_id"]:
                self.sizes[r["db_id"]] = self.sizes.get(r["db_id"], 0) + 1

    def _views(self) -> None:
        last: dict[str | None, str | None] = {}
        for v in self.d["views"]:
            did, host = v.get("database_id"), v.get("host_id")
            if not valid_id(v.get("id")) or v.get("type") not in VIEW_TYPES or not self.ok(did) or (did not in self.props and not host):
                continue
            cfg, at = dict(_check_json(v.get("config") or {})), host or did
            last[at] = _pos(v.get("position"), lambda: pos_between(last.get(at), None))
            if v["type"] == "dashboard":
                cfg["widgets"] = [w for w in cfg.get("widgets") or () if isinstance(w, dict) and self.ok(w.get("db"))]
            self.db.add(DbView(id=v["id"], database_id=did, host_id=host if valid_id(host) else None, name=str(v.get("name") or "")[:200], type=v["type"], config=cfg, position=last[at], created_by=self.tx.user))
        self.db.flush()
        have = set(self.db.scalars(select(DbView.database_id).where(DbView.database_id.in_(list(self.props)), DbView.host_id.is_(None)))) if self.props else set()
        for did in self.props.keys() - have:
            self.tx._add_view(did, {"name": "", "type": "table"})

    def _store(self) -> None:
        for i, blob in self.files.items():
            m = self.meta[i]
            page = self.map.get(m.get("page"))
            files.store(self.db, self.tx.ws, self.tx.user, str(m.get("name") or "file"), [blob], page_id=page if page in self.new else self.pages[0], max_bytes=self.limit, mime=str(m.get("mime") or "") or None, fid=self.map[i])

    def _docs(self) -> None:
        docs = self.d.get("docs") or {}
        self.known = {i for i, d in docs.items() if d.get("page") in self.new}
        own, more = [], []
        for i in self.known:
            js = {"type": "doc", "content": self._nodes(docs[i].get("content") or [])}
            (own if i in self.new else more).append((i, js))
        for i, lines in (self.d.get("fields") or {}).items():
            if i in self.new and lines:
                body = [x for k, (name, v) in enumerate(lines) for x in ([{"type": "hardBreak"}] if k else []) + [{"type": "text", "text": f"{name}: ", "marks": [{"type": "bold"}]}, {"type": "text", "text": str(v)}]]
                js = next((js for j, js in own if j == i), None)
                if js is None:
                    own.append((i, js := {"type": "doc", "content": []}))
                js["content"].insert(0, {"type": "paragraph", "content": body})
        derive.fresh(self.db, self.tx.user, own)
        for i, js in more:  # 同步块各有一份正文；搜索和反向链接算在它所在的页面上
            page = docs[i]["page"]
            ydoc.ensure_doc(self.db, page, page)
            ydoc.set_state(self.db, i, page, ydoc.from_json(js))
        for page in {docs[i]["page"] for i, _ in more}:
            derive.derive(self.db, page, self.tx.user, quiet=True)

    def _nodes(self, nodes: list[dict]) -> list[dict]:
        out: list[dict] = []
        said = lambda s: [{"type": "text", "text": s}] if s else []  # noqa: E731
        for n in nodes:
            t, a = n["type"], n.get("attrs") or {}
            if t == "text":
                if marks := n.get("marks"):
                    keep = [self._href(m) for m in marks]
                    n = {**n, "marks": [m for m in keep if m]}
            elif t == "mention" and a.get("kind") == "page" and not self.ok(a.get("id")):
                out += said(self.titles.get(a.get("id")) or a.get("label"))
                continue
            elif t == "mention" and a.get("kind") == "user" and not self.person(a.get("id")):
                out += said("@" + (self.names.get(a.get("id")) or a.get("label") or "?"))
                continue
            elif t in ("pageLink", "database") and not self.ok(i := a.get("pageId" if t == "pageLink" else "databaseId")):
                out.append({"type": "paragraph", "content": said(self.titles.get(i))})
                continue
            elif t == "syncedBlock" and a.get("docId") not in self.known and not self._synced(a.get("docId")):
                out += self._nodes((self.d.get("synced") or {}).get(a.get("docId")) or [])
                continue
            if n.get("content"):
                n = {**n, "content": self._nodes(n["content"])}
            out.append(n)
        return out

    def _synced(self, did) -> bool:
        d = self.db.get(Doc, did) if valid_id(did) else None
        return d is not None and self.ok(d.page_id)

    def _href(self, m: dict) -> dict | None:
        """写成完整网址的站内链接，搬了家就换成这里的；对方没跟来的去掉链接，留下文字。"""
        hit = re.match(r"^(https?://[^/]+)?/p/([0-9a-f]{32})(.*)$", str((m.get("attrs") or {}).get("href") or "")) if m["type"] == "link" else None
        if not hit:
            return m
        if hit[2] in self.new:
            return {**m, "attrs": {**m["attrs"], "href": f"/p/{hit[2]}{hit[3]}"}}
        return m if hit[1] or self.ok(hit[2]) else None

    def _after(self) -> None:
        tx = self.tx
        tx.access.invalidate()
        tx._schemas.clear()
        tx.to_index |= set(self.pages)
        tx.reload |= set(self.props)
        got: dict[str, Page] = {}
        dated = {(d, s["id"]) for d, l in self.props.items() for s in l.values() if s["type"] == "date"}
        late = [i for i, p in self.new.items() if p.get("db_id") in self.props and any((p["db_id"], k) in dated and isinstance(v, dict) and v.get("remind") for k, v in (p.get("props") or {}).items())]
        for part in chunks([i for i, p in self.new.items() if p.get("db_id") not in self.props] + late):
            got |= {p.id: p for p in self.db.scalars(select(Page).where(Page.id.in_(part)))}
        for i in late:
            tx._sync_date_reminders(got[i], got[i].props, tx.schema(got[i].db_id))
        for i, p in got.items():
            if not p.db_id:
                tx._pages[i] = p
                tx.touch(p, stamp=False)
        for did, n in self.sizes.items():
            activity(self.db, tx.ws, did, tx.user, "imported", {"count": n}, merge_ms=0)
        for did in self.props:
            if rule := (self.new[did].get("settings") or {}).get("row_access"):
                p = got[did]
                p.settings = {**(p.settings or {}), "row_access": tx._row_access(p, rule)}
        self.automations = self._automations()

    def _automations(self) -> int:
        """带过来但先停用：里面可能有往外发的网址，看过再打开。"""
        from .routers.databases import AutomationBody, _check
        n = 0
        for x in self.d.get("automations") or ():
            if x.get("database_id") not in self.props:
                continue
            try:
                body = AutomationBody(name=str(x.get("name") or "")[:200], trigger=_check_json(x["trigger"]), actions=[{**act, **({"user_ids": [u for u in act["user_ids"] if self.person(u)]} if act.get("user_ids") else {})} for act in x["actions"]], enabled=False)
                _check(body)
            except (ApiError, ValueError):
                continue
            self.db.add(Automation(id=new_id(), database_id=x["database_id"], name=body.name, trigger=body.trigger, actions=body.actions, enabled=False, created_by=self.tx.user, created_at=now() + n))
            n += 1
        return n


def load(tx, data: dict, blobs: dict[str, bytes], place: dict, limit: int) -> tuple[list[str], Loader]:
    try:
        x = Loader(tx, data, blobs, limit)
        return x.run(place), x
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError) as e:
        raise bad("parse_failed", NAME) from e
