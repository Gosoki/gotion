"""导入与导出：Markdown / HTML / CSV / Notion 导出包 ↔ 页面；另可导入 Word 与 Evernote。"""
import csv
import io
import re
import tempfile
import zipfile
from pathlib import PurePosixPath
from urllib.parse import unquote

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from .. import audit, derive, files, markdown_in, obsidian_in, render, settings, tabular, ydoc
from ..db import read_session, write_session
from ..deps import ClientId, CurUser, Db
from ..derive import backlink_map
from ..docx_in import parse_docx
from ..enex_in import parse_enex
from ..errors import bad
from ..models import DbProperty, Doc, Member, Page, User
from ..models import File as FileRow
from ..ops import Tx
from ..perms import EDIT, VIEW, Access, chunks, descendants_cte
from ..util import new_id, pos_sequence
from ..values import COLORS, LINK, to_plain
from ..wikilinks import WIKI, Linker, clean_ref, connect

router = APIRouter(prefix="/api")
UNZIP_RATIO = 5  # 一次导入解压后的总量上限 = 单文件上传上限的几倍


class Exporter:
    def __init__(self, db, user_id: str, root: Page, fmt: str, subpages: bool):
        self.db, self.fmt, self.a = db, fmt, Access(db, user_id)
        self.users = dict(db.execute(select(User.id, User.name).join(Member, Member.user_id == User.id).where(Member.workspace_id == root.workspace_id)).all())
        sub = descendants_cte([root.id])
        pages = [root] if not subpages else list(db.scalars(select(Page).where(Page.id.in_(select(sub.c.id)), Page.is_template.is_(False)).order_by(Page.position)))
        self.a.preload([p.id for p in pages])
        self.pages = {p.id: p for p in pages if p.id == root.id or (self.a.role(p.id) >= VIEW and not self.a.trashed(p.id))}
        self.root = root
        self.paths: dict[str, str] = {}
        self.assets: dict[str, str] = {}
        self._used: set[str] = set()
        self._next: dict[str, int] = {}
        self._schemas: dict[str, list[DbProperty]] = {}
        self.linked: dict[str, dict[str, list[str]]] = {}
        self._kids: dict[str | None, list[Page]] = {}
        for p in self.pages.values():
            self._kids.setdefault(p.parent_id, []).append(p)
        self.titles = {p.id: p.title for p in self.pages.values()}
        self._place(root, "")

    def _unique(self, path: str, ext: str) -> str:
        key = (path + ext).lower()
        out, i = path + ext, self._next.get(key, 2)
        while out.lower() in self._used:
            out, i = f"{path} ({i}){ext}", i + 1
        self._used.add(out.lower())
        self._next[key] = i
        return out

    def _place(self, p: Page, folder: str) -> None:
        base = folder + render.slug_name(p.title, "Untitled")
        ext = ".csv" if p.kind == "database" else (".html" if self.fmt == "html" else ".md")
        self.paths[p.id] = self._unique(base, ext)
        stem = self.paths[p.id][: -len(ext)]
        for c in self._kids.get(p.id, ()):
            if c.id != p.id:
                self._place(c, stem + "/")

    def _rel(self, src: str, dst: str) -> str:
        up = len(PurePosixPath(src).parts) - 1
        return "../" * up + render.q(dst)

    def ctx(self, page_id: str) -> render.Ctx:
        here = self.paths[page_id]

        def file_href(src: str) -> str:
            m = re.match(r"^/api/files/([0-9a-f]{32})/", src)
            if not m:
                return src
            fid = m.group(1)
            if fid not in self.assets:
                f = self.db.get(FileRow, fid)
                if f is None or not files.blob_path(f.sha256).exists() or f.workspace_id != self.root.workspace_id:
                    return src
                name, dot, ext = f.name.rpartition(".")
                self.assets[fid] = self._unique("assets/" + render.slug_name(name if dot else f.name, fid[-6:]), f".{ext}" if dot else "")
            return self._rel(here, self.assets[fid])

        def synced(doc_id):
            d = self.db.get(Doc, doc_id)
            return ydoc.original(ydoc.to_json(ydoc.load_state(self.db, doc_id))) if d and self.a.role(d.page_id) >= VIEW else None

        return render.Ctx(self.titles, self.users, lambda pid: self._rel(here, self.paths[pid]) if pid in self.paths else f"/p/{pid}", file_href, synced)

    def schema(self, db_id: str) -> list[DbProperty]:
        if db_id not in self._schemas:
            self._schemas[db_id] = list(self.db.scalars(select(DbProperty).where(DbProperty.database_id == db_id, DbProperty.deleted_at.is_(None)).order_by(DbProperty.position)))
            hide = self.a.hidden(db_id)
            self._schemas[db_id] = [s for s in self._schemas[db_id] if s.id not in hide]
        return self._schemas[db_id]

    def cell(self, p: Page, s: DbProperty) -> str:
        if s.type == "title":
            return p.title
        if s.type in ("created_time", "updated_time"):
            from datetime import datetime, timezone
            return datetime.fromtimestamp((p.created_at if s.type == "created_time" else p.updated_at) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")
        if s.type in ("created_by", "updated_by"):
            return self.users.get(p.created_by if s.type == "created_by" else p.updated_by, "")
        if s.type == "unique_id":
            prefix = (s.config or {}).get("prefix")
            return f"{prefix}-{p.num}" if prefix else str(p.num or "")
        v = (p.props or {}).get(s.id)
        if s.type == "backlinks":
            if p.db_id not in self.linked:
                self.linked[p.db_id] = backlink_map(self.db, self.a, p.db_id)
            v = self.linked[p.db_id].get(p.id)
        if s.type in ("relation", "page_ref", "backlinks", "text") and v:
            lack = [i for i in (LINK.findall(v) if s.type == "text" else v) if i not in self.titles]
            for part in chunks(lack):
                self.a.preload(part)
                self.titles.update({i: t for i, t in self.db.execute(select(Page.id, Page.title).where(Page.id.in_(part))) if self.a.role(i) >= VIEW})
        return to_plain(s.type, v, s.config or {}, self.users, self.titles)

    def body(self, p: Page) -> dict:
        return ydoc.original(ydoc.to_json(ydoc.load_state(self.db, p.id)))

    def document(self, p: Page) -> str:
        ctx, js = self.ctx(p.id), self.body(p)
        lack = [i for i in render.extract_refs(js).pages if i not in self.titles]
        if lack:
            self.a.preload(lack)
            self.titles.update({i: t for i, t in self.db.execute(select(Page.id, Page.title).where(Page.id.in_(lack))) if self.a.role(i) >= VIEW})
        meta = [(s.name, self.cell(p, s)) for s in self.schema(p.db_id) if s.type != "title"] if p.db_id else []
        meta = [(k, v) for k, v in meta if v]
        if self.fmt == "html":
            from html import escape
            props = f"<dl class='props'>{''.join(f'<dt>{escape(k)}</dt><dd>{escape(v)}</dd>' for k, v in meta)}</dl>" if meta else ""
            return render.html_page(p.title, p.icon, render.to_html(js, ctx), props)
        head = f"# {p.icon + ' ' if p.icon and not p.icon.startswith(('lucide:', '/')) else ''}{p.title or 'Untitled'}\n\n"
        return head + ("".join(f"{k}: {v}\n" for k, v in meta) + "\n" if meta else "") + render.to_markdown(js, ctx)

    def table(self, p: Page) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        cols = [s for s in self.schema(p.id) if s.type not in ("formula", "rollup", "button")]
        cols.sort(key=lambda s: s.type != "title")
        w.writerow([s.name for s in cols])
        for r in self.db.scalars(select(Page).where(Page.db_id == p.id, Page.trashed_at.is_(None), Page.is_template.is_(False)).order_by(Page.position)):
            if self.a.role(r.id) >= VIEW:
                # 以 = + - @ 开头的单元格在 Excel 里会被当公式执行，加前导单引号
                w.writerow([("'" + c if re.match(r"^[=+@]|^-(?!\d)", c) else c) for c in (self.cell(r, s) for s in cols)])
        return "\ufeff" + buf.getvalue()

    def write(self, z: zipfile.ZipFile) -> None:
        for pid, path in self.paths.items():
            p = self.pages[pid]
            if p.kind == "database":
                z.writestr(path, self.table(p))
                if self.db.get(Doc, pid):
                    z.writestr(path[:-4] + (".html" if self.fmt == "html" else ".md"), self.document(p))
            else:
                z.writestr(path, self.document(p))
        for fid, path in self.assets.items():
            z.write(files.blob_path(self.db.get(FileRow, fid).sha256), path)


def _zip_response(name: str, build) -> FileResponse:
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        build(z)
    tmp.close()
    import os
    return FileResponse(tmp.name, media_type="application/zip", filename=f"{name}.zip", background=BackgroundTask(os.unlink, tmp.name))


@router.get("/pages/{pid}/export")
def export_page(pid: str, db: Db, user: CurUser, format: str = "md", subpages: bool = False):
    if format not in ("md", "html", "csv"):
        raise bad("invalid_value")
    a = Access(db, user.id)
    a.require(pid, VIEW)
    a.may_export(a.node(pid).workspace_id)
    with write_session() as w:
        audit.log_page(w, a, user.id, "page.export", pid, format=format)
    e = Exporter(db, user.id, db.get(Page, pid), format, subpages)
    return _zip_response(render.slug_name(e.root.title, "Untitled"), e.write)


@router.get("/pages/{pid}/markdown")
def page_markdown(pid: str, db: Db, user: CurUser):
    Access(db, user.id).require(pid, VIEW)
    return {"markdown": Exporter(db, user.id, db.get(Page, pid), "md", False).document(db.get(Page, pid))}


@router.get("/pages/{pid}/print", response_class=HTMLResponse)
def page_html(pid: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    a.require(pid, VIEW)
    a.may_export(a.node(pid).workspace_id)
    e = Exporter(db, user.id, db.get(Page, pid), "html", False)
    p = e.root
    return render.html_page(p.title, p.icon, render.to_html(e.body(p), render.Ctx(e.titles, e.users)))


@router.get("/workspaces/{ws_id}/export")
def export_workspace(ws_id: str, db: Db, user: CurUser, format: str = "md"):
    a = Access(db, user.id)
    a.require_member(ws_id, "owner", "admin", "member")
    a.may_export(ws_id)
    with write_session() as w:
        audit.log(w, ws_id, user.id, "workspace.export", format=format)
    roots = [p for p in db.scalars(select(Page).where(Page.workspace_id == ws_id, Page.parent_id.is_(None), Page.trashed_at.is_(None)).order_by(Page.position)) if a.role(p.id) >= VIEW]

    def build(z):
        used = set()
        for r in roots:
            e = Exporter(db, user.id, r, "html" if format == "html" else "md", True)
            top = render.slug_name(r.title, "Untitled")
            while top.lower() in used:
                top += "_"
            used.add(top.lower())
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as inner:
                e.write(inner)
            with zipfile.ZipFile(buf) as inner:
                for n in inner.namelist():
                    z.writestr(f"{top}/{n}", inner.read(n))
    return _zip_response("gotion-export", build)


# ── 导入 ─────────────────────────────────────────────────
_NOTION_ID = re.compile(r"\s[0-9a-f]{32}(?=$|/|\.)")


def _clean_name(path: str) -> str:
    return _NOTION_ID.sub("", path)


class FileLinker(Linker):
    """[[…]] 先在这批文件里找（文件名、路径、别名），再到工作区里按标题找。"""

    def __init__(self, tx: Tx):
        super().__init__(tx.db, tx.access, tx.ws)
        self.here = ""  # 正在处理的文件所在的文件夹：重名时先认同一个文件夹里的
        self.by_name: dict[str, list[tuple[str, str]]] = {}  # 小写文件名 -> [(小写路径, 页面)]
        self.alias: dict[str, str] = {}
        self.seen: dict[str, str | None] = {}

    @staticmethod
    def key(ref: str) -> str:
        return clean_ref(ref)

    def add(self, stem: str, pid: str) -> None:
        for s in {stem, _clean_name(stem)}:
            l = self.by_name.setdefault(PurePosixPath(s).name.lower(), [])
            if (s.lower(), pid) not in l:
                l.append((s.lower(), pid))

    def link(self, ref: str) -> str | None:
        key = clean_ref(ref).lower()
        if not key:  # [[#小节]]：指本页的某一节
            return None
        hits = [(s, i) for s, i in self.by_name.get(key.rsplit("/", 1)[-1], ()) if s == key or s.endswith("/" + key)]
        if hits:
            return min(hits, key=lambda h: (h[0].rpartition("/")[0] != self.here, h[0].count("/"), len(h[0])))[1]
        if key in self.alias:
            return self.alias[key]
        if key not in self.seen:
            self.seen[key] = super().link(clean_ref(ref))
        return self.seen[key]


class Importer:
    """把一批文件变成页面树。文件夹 = 子页面；CSV = 数据库；与 CSV 同名文件夹里的 .md = 该行正文。"""

    def __init__(self, tx: Tx, parent: dict, limit: int, locale: str = "zh", tz: int = 0):
        self.tx, self.parent, self.limit, self.locale, self.tz = tx, parent, limit, locale, tz
        self.created: list[str] = []
        self.links: dict[str, str] = {}
        self.docs: dict[str, tuple[str, dict]] = {}
        self.files: dict[str, bytes] = {}
        self.wiki, self.vault = FileLinker(tx), False
        self.by_notion: dict[str, str] = {}  # Notion 文件名里的编号 -> 页面
        self.tables: list[str] = []
        self.meta: dict[str, dict] = {}
        self.text: dict[str, str] = {}
        self.base: dict[str, str] = {}
        self._board_dirs: dict[str, list[str]] = {}

    def run(self, entries: dict[str, bytes]) -> None:
        # Notion 的「包中包」
        for n in [n for n in entries if n.lower().endswith(".zip")]:
            data = entries.pop(n)
            entries |= read_zip(data, self.limit * UNZIP_RATIO - sum(map(len, entries.values())))
        names = [n for n in entries if not n.startswith("__MACOSX") and not any(x.startswith(".") for x in PurePosixPath(n).parts)]
        self.files = {n: entries[n] for n in names}
        self._notes(entries)
        csvs = [n for n in names if n.lower().endswith(".csv") and not n.lower().endswith("_all.csv")]
        alls = {n[:-8] + ".csv": n for n in names if n.lower().endswith("_all.csv")}
        docs = [n for n in names if n.lower().endswith((".md", ".markdown", ".txt", ".html", ".htm", ".docx"))]
        rows_of: dict[str, dict[str, str]] = {}
        row_at: dict[str, str] = {}  # 属性区变成的表里，每个文件对应的那一行
        boards = self._board_dirs = self._boards(docs, csvs)
        # 文件夹 → 页面。Notion 新版导出里文件名带 ID、对应的文件夹不带，所以去掉 ID 的路径也登记一份
        dirs: dict[str, str] = {}
        # 按层级由浅入深建，保证父级先存在；同一层先建数据库，下一层的 .md 才能认领自己对应的行
        for path in sorted(csvs + docs, key=lambda n: (n.count("/"), n not in csvs, n)):
            stem = path.rsplit(".", 1)[0]
            if path in csvs:
                pid = self._make(PurePosixPath(_clean_name(stem)).name, self._parent_of(path, dirs), "database")
                self._claim(dirs, stem, pid)
                headers, body = tabular.parse("x.csv", self.files[alls.get(path, path)])
                tabular.import_rows(self.tx, pid, headers, body, fresh=True, locale=self.locale)
                self.tx.db.flush()
                titles = {t.strip().lower(): i for i, t in self.tx.db.execute(select(Page.id, Page.title).where(Page.db_id == pid))}
                for key in {stem, _clean_name(stem)}:
                    rows_of[key] = {**titles, **rows_of.get(key, {})}
                self._register(path, pid)
                self.tables.append(pid)
                continue
            title, js = self._parse(path)
            folder = str(PurePosixPath(path).parent)
            if folder in boards and path not in row_at:
                row_at |= self._board(folder, boards[folder], dirs)
            if path in row_at:
                self._register(path, row_at[path])
                self.docs[path] = (row_at[path], js)
                continue
            row = (rows_of.get(folder) or rows_of.get(_clean_name(folder)) or {}).get((title or "").strip().lower())
            if row:
                pid, js = row, _strip_props(js)
            elif stem in dirs:
                pid = dirs[stem]
            else:
                pid = self._make(title or PurePosixPath(_clean_name(stem)).name, self._parent_of(path, dirs), "page")
                self._claim(dirs, stem, pid)
            self._register(path, pid)
            self.docs[path] = (pid, js)
        for n in names:
            if n.lower().endswith(".enex"):
                self._notebook(n, self._parent_of(n, dirs))
        self.tx.db.flush()
        for did in self.tables:
            connect(self.tx, did, self.wiki, fresh=True, by_notion=self.by_notion.get)
        if self.vault:
            self.wiki.titles([i for l in self.wiki.by_name.values() for _, i in l])
            self.wiki.expect(k for x in self.text.values() for m in WIKI.finditer(x) if (k := clean_ref(m[1])) and k.rsplit("/", 1)[-1].lower() not in self.wiki.by_name)
        ready: dict[str, dict] = {}
        for path, (pid, js) in self.docs.items():
            if self.vault and path.lower().endswith((".md", ".markdown")):
                self.wiki.here = str(PurePosixPath(path).parent).lower()
                js = obsidian_in.highlight(self.wiki.doc(js))
            js = self._relink(path, pid, js)
            if js.get("content") and pid not in ready:
                ready[pid] = js
            elif js.get("content"):  # 两个文件落到同一页（同名的 .md 和 .html）：接在后面
                ready[pid] = {**js, "content": ready[pid]["content"] + js["content"]}
        self.tx.db.flush()
        derive.fresh(self.tx.db, self.tx.user, list(ready.items()))
        self.tx.to_index |= ready.keys()

    def _register(self, path: str, pid: str) -> None:
        stem = path.rsplit(".", 1)[0]
        self.links[path] = pid
        self.wiki.add(stem, pid)
        if m := re.search(r"[ -]([0-9a-f]{32})$", stem):
            self.by_notion[m[1]] = pid
        names = (self.meta.get(path) or {}).get("aliases") or []
        for a in names if isinstance(names, list) else [names]:
            self.wiki.alias.setdefault(str(a).strip().lower(), pid)

    def _notes(self, entries: dict[str, bytes]) -> None:
        """先看一遍 .md：属性区取出来；有没有 [[链接]]，决定按不按 Obsidian 的习惯读。"""
        for n, raw in self.files.items():
            if n.lower().endswith((".md", ".markdown")):
                self.meta[n], self.text[n] = obsidian_in.front_matter(_decode(raw))
        notion = any(_NOTION_ID.search(n) for n in self.files)  # Notion 导出的文件名带编号，按它自己的规矩来
        self.vault = not notion and (any("/.obsidian/" in "/" + n for n in entries) or any(WIKI.search(obsidian_in.no_code(x)) for x in self.text.values()))
        if self.vault:
            for n in sorted(self.files, key=lambda n: -n.count("/")):  # 附件只写文件名也找得到；重名时认最浅的
                self.base[PurePosixPath(n).name.lower()] = n

    def _boards(self, docs: list[str], csvs: list[str]) -> dict[str, list[str]]:
        """一个文件夹里的笔记大多写了属性，就是一张表：文件夹 -> 其中的笔记。还有下级文件夹的不算，免得层级乱掉。"""
        out: dict[str, list[str]] = {}
        for n in docs:
            out.setdefault(str(PurePosixPath(n).parent), []).append(n)
        busy = {str(d) for n in docs + csvs for d in PurePosixPath(n).parent.parents} | {n.rsplit(".", 1)[0] for n in csvs}
        return {d: l for d, l in out.items() if d != "." and d not in busy and (k := sum(bool(self.meta.get(n)) for n in l)) >= 2 and k * 2 >= len(l)}

    def _board(self, folder: str, paths: list[str], dirs: dict[str, str]) -> dict[str, str]:
        metas = [self.meta.get(n) or {} for n in paths]
        keys = list(dict.fromkeys(k for m in metas for k in m if any(obsidian_in.plain(x.get(k)) for x in metas)))[:60]
        lists = [k for k in keys if all(obsidian_in.is_list(m[k]) for m in metas if m.get(k)) or k.lower() in ("tags", "tag") and not any("[[" in str(m.get(k)) for m in metas)]
        first = {"zh": "名称", "ja": "名前"}.get(self.locale[:2], "Name")
        first += "*" * (first.lower() in {k.lower() for k in keys})
        did = self._make(_clean_name(PurePosixPath(folder).name), dirs.get(folder) or self._parent_of(folder + "/x", dirs, make=False), "database",
                         [{"id": "title", "name": first, "type": "title"}, *({"id": new_id()[-12:], "name": k, "type": "multi_select", "config": {"options": []}} for k in lists)])
        dirs.setdefault(folder, did)
        stems = [PurePosixPath(n).stem for n in paths]
        cell = lambda m, k: re.sub(r"(^|,\s*)#", r"\1", obsidian_in.plain(m.get(k)).replace(" #", ", #")) if k in lists else obsidian_in.plain(m.get(k))  # noqa: E731
        tabular.import_rows(self.tx, did, [first, *keys], [[s, *(cell(m, k) for k in keys)] for s, m in zip(stems, metas)], fresh=True, locale=self.locale)
        self.tables.append(did)
        self.wiki.add(folder, did)
        ids = dict(self.tx.db.execute(select(Page.title, Page.id).where(Page.db_id == did)).all())
        return {n: ids[s] for n, s in zip(paths, stems) if s in ids}

    def _notebook(self, path: str, parent: str | None) -> None:
        """Evernote 的笔记本变成数据库，一条笔记一行，标签、创建时间、来源网址各占一列。"""
        notes, media = parse_enex(self.files[path], PurePosixPath(path).name + ".files/", self.tz)
        self.files |= {str(PurePosixPath(path).parent / k): v for k, v in media.items()}
        names = {"zh": ("标题", "标签", "创建时间", "来源"), "ja": ("タイトル", "タグ", "作成日時", "ソース")}.get(self.locale[:2], ("Title", "Tags", "Created", "Source"))
        tags = {t: new_id()[-12:] for n in notes for t in n["tags"]}
        props = [{"id": "title", "name": names[0], "type": "title"},
                 {"id": "tags", "name": names[1], "type": "multi_select", "config": {"options": [{"id": i, "name": t, "color": COLORS[k % len(COLORS)]} for k, (t, i) in enumerate(tags.items())]}},
                 {"id": "created", "name": names[2], "type": "date"}]
        if any(n["url"] for n in notes):
            props.append({"id": "source", "name": names[3], "type": "url"})
        did = self._make(PurePosixPath(path).stem, parent, "database", props)
        self.links[path] = did
        for k, (n, pos) in enumerate(zip(notes, pos_sequence(len(notes)))):
            pid, vals = new_id(), {"tags": [tags[t] for t in n["tags"]], "created": n["created"] and {"start": n["created"]}, "source": n["url"]}
            self.tx.page_create({"id": pid, "db_id": did, "title": n["title"], "position": pos, "props": {a: b for a, b in vals.items() if b}})
            self.links[f"{path}#{k}"] = pid
            self.docs[f"{path}#{k}"] = (pid, n["doc"])

    @staticmethod
    def _claim(dirs: dict[str, str], stem: str, pid: str) -> None:
        dirs[stem] = pid
        dirs.setdefault(_clean_name(stem), pid)

    def _parent_of(self, path: str, dirs: dict[str, str], make: bool = True) -> str | None:
        """make=False：不为最里面这层文件夹建页面（它马上会变成一张表）。"""
        cur = PurePosixPath(path).parent if make else PurePosixPath(path).parent.parent
        while str(cur) not in (".", "/"):
            if pid := dirs.get(str(cur)) or dirs.get(_clean_name(str(cur))):
                return pid
            has_doc = any(f"{cur}{ext}" in self.files for ext in (".md", ".html", ".csv"))
            if not has_doc:
                pid = self._make(_clean_name(cur.name), self._parent_of(str(cur), dirs), "page")
                dirs[str(cur)] = pid
                return pid
            cur = cur.parent
        return None

    def _make(self, title: str, parent: str | None, kind: str, properties: list[dict] | None = None) -> str:
        pid = new_id()
        place = {"parent_id": parent} if parent else self.parent
        extra = {"properties": properties or [{"id": "title", "name": "Name", "type": "title"}]} if kind == "database" else {}
        self.tx.page_create({"id": pid, "kind": kind, "title": title, **place, **extra})
        if not parent:
            self.created.append(pid)
        return pid

    def _parse(self, path: str) -> tuple[str, dict]:
        raw = self.files[path]
        if path.lower().endswith(".docx"):
            title, js, images = parse_docx(raw, PurePosixPath(path).name + ".files/", self.limit * UNZIP_RATIO)
            base = PurePosixPath(path).parent
            self.files |= {str(base / k): v for k, v in images.items()}
            return title, js
        text = _decode(raw)
        low = path.lower()
        if low.endswith((".html", ".htm")):
            from ..html_in import parse_html
            title, js = parse_html(text)
            return title, js
        if low.endswith(".txt"):
            return "", {"type": "doc", "content": [{"type": "paragraph", **({"content": [{"type": "text", "text": ln}]} if ln else {})} for ln in text.splitlines()[:20000]]}
        text, meta = self.text.get(path, text), self.meta.get(path) or {}
        js = markdown_in.parse(obsidian_in.prepare(text) if self.vault else text, breaks=self.vault)
        first, stem = (js["content"] or [{}])[0], PurePosixPath(path).stem
        if self.vault:  # 笔记名就是文件名，[[…]] 也是照它写的；正文里另起的大标题留在正文
            if first.get("type") == "heading" and "".join(x.get("text", "") for x in first.get("content") or ()).strip().lower() == stem.lower():
                js["content"].pop(0)
            return stem, self._with_meta(path, js, meta)
        js, name = self._with_meta(path, js, {k: v for k, v in meta.items() if k != "title"}), obsidian_in.plain(meta.get("title"))
        if name:
            return name, js
        if first.get("type") == "heading" and first["attrs"]["level"] == 1:
            js["content"].pop(0)
            return "".join(x.get("text", "") for x in first.get("content") or ()), js
        return "", js

    def _with_meta(self, path: str, js: dict, meta: dict) -> dict:
        """没能变成表格列的属性，写在正文最前面，不丢。"""
        lines = [(k, obsidian_in.plain(v)) for k, v in meta.items()] if str(PurePosixPath(path).parent) not in self._board_dirs else []
        body = [x for i, (k, v) in enumerate((k, v) for k, v in lines if v) for x in ([{"type": "hardBreak"}] if i else []) + [{"type": "text", "text": f"{k}: ", "marks": [{"type": "bold"}]}, {"type": "text", "text": v}]]
        return {**js, "content": [{"type": "paragraph", "content": body}, *js["content"]]} if body else js

    def _relink(self, path: str, pid: str, js: dict) -> dict:
        base = PurePosixPath(path).parent

        def resolve(href: str) -> str | None:
            if not href or re.match(r"^[a-z]+:|^[/#]", href, re.I):
                return None
            parts: list[str] = [] if str(base) == "." else list(base.parts)
            for seg in unquote(href.split("#")[0]).split("/"):
                if seg == "..":
                    parts = parts[:-1]
                elif seg not in (".", ""):
                    parts.append(seg)
            return "/".join(parts)

        def upload(target: str) -> dict | None:
            if target not in self.files:
                target = self.base.get(PurePosixPath(target).name.lower(), "")
            data = self.files.get(target)
            if data is None:
                return None
            f = files.store(self.tx.db, self.tx.ws, self.tx.user, PurePosixPath(target).name, [data], page_id=pid, max_bytes=self.limit)
            return files.to_json(f)

        def visit(n: dict) -> dict:
            if n.get("type") in ("image", "file", "video", "audio"):
                a = dict(n["attrs"])
                t = resolve(a.get("src") or "")
                f = upload(t) if t else None
                if f:
                    a["src"], a["name"] = f["url"], f["name"]
                    kind = next((k for k in ("image", "video", "audio") if f["mime"].startswith(k + "/")), "file")
                    if kind != "image":
                        a["size"] = f["size"]
                    if n["type"] == "image" and kind != "image":  # ![[录音.m4a]]、![[合同.pdf]]
                        return {"type": kind, "attrs": a}
                return {**n, "attrs": a}
            for m in n.get("marks") or ():
                if m["type"] == "link":
                    href = m["attrs"].get("href") or ""
                    t = resolve(href)
                    if (old := re.search(r"notion\.(?:so|com)/[^\s()]*?([0-9a-f]{32})(?:[?#]|$)", href)) and old[1] in self.by_notion:
                        return {"type": "mention", "attrs": {"kind": "page", "id": self.by_notion[old[1]], "label": n.get("text", "")}}
                    if t in self.links:
                        return {"type": "mention", "attrs": {"kind": "page", "id": self.links[t], "label": n.get("text", "")}}
            if n.get("content"):
                n = {**n, "content": [visit(c) for c in n["content"]]}
                c = n["content"]
                if n["type"] == "paragraph" and len(c) == 1 and c[0]["type"] == "mention" and c[0]["attrs"]["kind"] == "page":
                    return {"type": "pageLink", "attrs": {"pageId": c[0]["attrs"]["id"]}}
            return n
        return visit(js)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030", "replace")


def _strip_props(js: dict) -> dict:
    """Notion 导出的行页面开头是「属性: 值」文本，这些已经在 CSV 里了。"""
    c = list(js.get("content") or [])
    if c and c[0]["type"] == "paragraph" and re.match(r"^[^:\n]{1,60}: ", "".join(x.get("text", "") for x in c[0].get("content") or ())):
        c = c[1:]
    return {**js, "content": c}


def read_zip(data: bytes, room: int) -> dict[str, bytes]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > 50_000 or sum(i.file_size for i in infos) > room:
                raise bad("too_large")
            out = {}
            for i in infos:
                name = i.filename
                if not i.flag_bits & 0x800:  # 未标 UTF-8 的旧 zip，中文名按 cp437 误读，尝试还原
                    try:
                        name = name.encode("cp437").decode("utf-8")
                    except (UnicodeDecodeError, UnicodeEncodeError):
                        try:
                            name = i.filename.encode("cp437").decode("gb18030")
                        except (UnicodeDecodeError, UnicodeEncodeError):
                            name = i.filename
                out[name.replace("\\", "/").lstrip("/")] = z.read(i)
            return out
    except zipfile.BadZipFile as e:
        raise bad("parse_failed", "zip") from e


@router.post("/workspaces/{ws_id}/import")
def import_files(ws_id: str, user: CurUser, cid: ClientId, upload: list[UploadFile] = File(...), parent_id: str | None = Form(None), teamspace_id: str | None = Form(None)):
    with read_session() as db:
        limit = settings.get(db, "max_upload_mb") * 1048576
    entries: dict[str, bytes] = {}
    for f in upload:
        data = f.file.read(limit + 1)
        if len(data) > limit:
            raise bad("file_too_large")
        name = f.filename or "file"
        if name.lower().endswith(".zip"):
            entries |= read_zip(data, limit * UNZIP_RATIO - sum(map(len, entries.values())))
        elif name.lower().endswith((".xlsx", ".xlsm")):
            headers, body = tabular.parse(name, data)
            buf = io.StringIO()
            csv.writer(buf).writerows([headers, *body])
            entries[name.rsplit(".", 1)[0] + ".csv"] = buf.getvalue().encode()
        else:
            entries[name] = data
    with write_session() as db:
        t = Tx(db, ws_id, user.id, None)
        if parent_id:
            t.page(parent_id, EDIT)
        t.automated = True
        imp = Importer(t, {"parent_id": parent_id} if parent_id else {"teamspace_id": teamspace_id} if teamspace_id else {}, limit, (user.settings or {}).get("locale", "zh"), int((user.settings or {}).get("tz_offset", 0)))
        imp.run(entries)
        if not imp.created:
            raise bad("nothing_to_import")
        t.finish()
        return {"pages": imp.created, "count": len(imp.links)}
