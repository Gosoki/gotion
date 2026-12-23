"""正文变更后的派生处理：全文索引、反向链接、提及通知、提醒、历史版本、增量压缩。"""
from datetime import timedelta

from sqlalchemy import delete, func, insert, select

from . import events, fts, serialize, settings, ydoc
from .models import DbProperty, Doc, DocUpdate, Page, PageLink, PageText, PageVersion, Reminder
from .notify import activity, notify
from .perms import VIEW, Access, chunks
from .render import Refs, extract_refs, parse_when, to_text
from .util import new_id, now, tz_of
from .values import LINK, link_ids

MIN = 60_000
OFFSETS = {"at": 0, "5m": 5 * MIN, "15m": 15 * MIN, "30m": 30 * MIN, "1h": 60 * MIN, "1d": 1440 * MIN, "2d": 2880 * MIN, "1w": 10080 * MIN}


def props_text(props: dict, schema: dict[str, DbProperty]) -> str:
    """行属性里可搜索的文字。隐藏的列不收：能搜到这一行的人不一定能看那一列。"""
    out = []
    for pid, v in props.items():
        p = schema.get(pid)
        if p is None or v in (None, "", []) or (p.config or {}).get("restrict") == "hidden":
            continue
        if p.type in ("text", "url", "email", "phone"):
            out.append(LINK.sub(" ", str(v)))  # 链接的标题不进索引：能搜到这一行的人不一定能看对方
        elif p.type in ("select", "status", "multi_select"):
            names = {o["id"]: o.get("name", "") for o in (p.config or {}).get("options", [])}
            out += [names.get(i, "") for i in (v if isinstance(v, list) else [v])]
        elif p.type == "place":
            out += [v.get("name", ""), v.get("address", "")]
        elif p.type == "files":
            out += [f.get("name", "") for f in v if isinstance(f, dict)]
    return "\n".join(filter(None, out))


def reindex(db, page: Page, body: str | None = None, schema=None) -> None:
    if body is None:
        row = db.get(PageText, page.id)
        body = row.text if row else ""
    if page.db_id and page.props and schema is None:
        schema = {p.id: p for p in db.scalars(select(DbProperty).where(DbProperty.database_id == page.db_id, DbProperty.deleted_at.is_(None)))}
    fts.index(db, page.workspace_id, page.id, page.title or "", "\n".join(filter(None, (props_text(page.props, schema) if page.db_id and page.props else "", body))))


def reindex_many(db, pages: list[Page], schema_of) -> None:
    for part in chunks(pages):
        ids = [p.id for p in part]
        texts = dict(db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_(ids))).all())
        fts.remove(db, ids)
        fts.index_new(db, part[0].workspace_id, [(p.id, p.title or "", "\n".join(filter(None, (props_text(p.props, schema_of(p.db_id)) if p.db_id and p.props else "", texts.get(p.id))))) for p in part])


def reindex_db(db, did: str, schema: dict[str, DbProperty], cols: set[str]) -> None:
    """这几列的可见范围变了：填过它们的行，搜索内容与反向链接立刻重算。"""
    reindex_rows(db, [p for p in db.execute(ROW.where(Page.db_id == did)) if cols & (p.props or {}).keys()], schema)


ROW = select(Page.id, Page.workspace_id, Page.title, Page.props, Page.is_template)


def reindex_rows(db, rows: list, schema: dict[str, DbProperty]) -> None:
    """同一张表里的一批行（ROW 查出来的）：成批重算搜索内容和反向链接。"""
    live = {k: s for k, s in schema.items() if not s.deleted_at}
    for part in chunks(rows):
        ids = [p.id for p in part]
        texts = dict(db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_(ids))).all())
        fts.remove(db, ids)
        fts.index_new(db, part[0].workspace_id, [(p.id, p.title or "", "\n".join(filter(None, (props_text(p.props or {}, live), texts.get(p.id))))) for p in part])
    sync_links(db, rows, schema)


def sync_links(db, pages: list[Page], schema: dict[str, DbProperty]) -> None:
    """把同一个库里这些行的属性链接记进反向链接。"""
    want = {(p.id, t) for p in pages if not p.is_template for t in link_ids(p.props or {}, schema) if t != p.id}
    have: set[tuple[str, str]] = set()
    for part in chunks([p.id for p in pages]):
        have |= {tuple(r) for r in db.execute(select(PageLink.source_id, PageLink.target_id).where(PageLink.source_id.in_(part), PageLink.kind == "prop"))}
    for s, t in have - want:
        db.execute(delete(PageLink).where(PageLink.source_id == s, PageLink.target_id == t, PageLink.kind == "prop"))
    db.add_all(PageLink(source_id=s, target_id=t, kind="prop") for s, t in want - have)
    db.flush()
    if pages:
        emit_links(db, pages[0].workspace_id, {t for _, t in want ^ have})


def emit_links(db, workspace_id: str, targets: set[str]) -> None:
    """这些页面「被谁链接」有变化。只通知 id，内容由客户端按自己的权限去取。"""
    ids = sorted(targets)
    for part in chunks(ids[:5000]):
        events.emit(db, f"ws:{workspace_id}", {"type": "links", "targets": part})


def backlink_map(db, access, did: str) -> dict[str, list[str]]:
    """整张表每一行被谁链接：{行: [来源页面]}，只含看得到的来源。"""
    pairs = db.execute(select(PageLink.target_id, PageLink.source_id).join(Page, Page.id == PageLink.target_id).where(Page.db_id == did, Page.trashed_at.is_(None), PageLink.kind != "user").distinct().limit(50_000)).all()
    access.preload(list({s for _, s in pairs}))
    out: dict[str, list[str]] = {}
    for target, source in pairs:
        if access.role(source) >= VIEW and not access.trashed(source):
            out.setdefault(target, []).append(source)
    return out


def reminder_time(start: str, remind: str, tz_offset_min: int = 0) -> int | None:
    """tz_offset_min：用户时区相对 UTC 的分钟数，只用于「全天」日期（按当地 9 点提醒）。"""
    parsed = parse_when(start)
    if parsed is None or remind not in OFFSETS:
        return None
    d, has_time = parsed
    if not has_time:
        d = d + timedelta(hours=9) - timedelta(minutes=tz_offset_min)
    return int(d.timestamp() * 1000) - OFFSETS[remind]


def reminds(access, db_id: str | None, source: str) -> bool:
    """日期列后来对这个人隐藏了：之前排好的提醒不再给他。"""
    return not (db_id and source.startswith("p:") and source[2:] in access.hidden(db_id))


def sync_reminders(db, page_id: str, prefix: str, wanted: dict[str, int]) -> None:
    """wanted: {来源键|用户: 触发时间}。时间没变的保留（含已发送状态），过期的旧提醒不补发。"""
    existing = {r.id: r for r in db.scalars(select(Reminder).where(Reminder.page_id == page_id, Reminder.source.like(f"{prefix}%")))}
    keep = set()
    for key, at in wanted.items():
        source, user_id = key.rsplit("|", 1)
        rid = f"{page_id}:{source}:{user_id}"[:100]
        keep.add(rid)
        r = existing.get(rid)
        if r is None:
            db.add(Reminder(id=rid, page_id=page_id, user_id=user_id, source=source[:80], remind_at=at, sent_at=now() if at < now() - 5 * MIN else None))
        elif r.remind_at != at:
            r.remind_at, r.sent_at = at, (now() if at < now() - 5 * MIN else None)
    for rid, r in existing.items():
        if rid not in keep:
            db.delete(r)


def derive(db, doc_id: str, actor: str | None, *, force_version: bool = False, quiet: bool = False, again: bool = False) -> None:
    doc = db.get(Doc, doc_id)
    if doc is None:
        return
    page = db.get(Page, doc.page_id)
    if page is None:
        return
    newest = lambda: db.scalar(select(func.max(DocUpdate.id)).join(Doc, Doc.id == DocUpdate.doc_id).where(Doc.page_id == page.id)) or 0  # noqa: E731
    seq = newest()
    state = ydoc.load_state(db, page.id)
    js = ydoc.original(ydoc.to_json(state))
    refs, body = extract_refs(js), to_text(js)
    for sid in db.scalars(select(Doc.id).where(Doc.page_id == page.id, Doc.id != page.id)):
        sub = ydoc.original(ydoc.to_json(ydoc.load_state(db, sid)))
        extra: Refs = extract_refs(sub)
        refs.pages |= extra.pages
        refs.users |= extra.users
        refs.reminders += extra.reminders
        body += "\n" + to_text(sub)
    body = body.replace("\x00", "")
    # 解析正文很慢，做完才锁住这一页；同时换成最新内容，免得把别人刚改的标题按旧值推出去
    db.refresh(page, with_for_update=True)
    if not again and newest() != seq:  # 读完到锁上之间又有人写了：锁着重读一遍，免得旧内容盖掉别的进程刚写好的索引
        return derive(db, doc_id, actor, force_version=force_version, quiet=quiet, again=True)

    row = db.get(PageText, page.id)
    text_changed = row is None or row.text != body
    if row is None:
        db.add(PageText(page_id=page.id, text=body))
    else:
        row.text = body

    old = set(db.execute(select(PageLink.target_id, PageLink.kind).where(PageLink.source_id == page.id, PageLink.kind != "prop")).all())
    new = {(t, "page") for t in refs.pages if t != page.id} | {(u, "user") for u in refs.users}
    for t, k in {tuple(o) for o in old} - new:
        db.execute(delete(PageLink).where(PageLink.source_id == page.id, PageLink.target_id == t, PageLink.kind == k))
    added = new - {tuple(o) for o in old}
    for t, k in added:
        db.add(PageLink(source_id=page.id, target_id=t, kind=k))
    emit_links(db, page.workspace_id, {t for t, k in new ^ {tuple(o) for o in old} if k == "page"})

    if actor:
        from .models import User
        u = db.get(User, actor)
        tz = tz_of(u.settings) if u else 0
        targets = refs.users or {actor}
        wanted = {}
        for key, start, remind in refs.reminders:
            at = reminder_time(start, remind, tz)
            if at:
                wanted.update({f"{key}|{t}": at for t in targets})
        sync_reminders(db, page.id, "m:", wanted)
        if not quiet:
            for t, k in added:
                if k == "user":
                    notify(db, user_id=t, workspace_id=page.workspace_id, type="mention", page_id=page.id, actor_id=actor, data={"title": page.title})
            activity(db, page.workspace_id, page.id, actor, "content")
            page.updated_at, page.updated_by = now(), actor

    if text_changed or force_version:
        reindex(db, page, body)
    _snapshot(db, page, state, actor, force_version)
    doc.derived_seq = max(doc.derived_seq or 0, seq)
    doc.updated_at = now()
    db.flush()
    ydoc.compact(db, doc_id)
    if actor and not quiet:
        emit_page(db, page)


def fresh(db, actor: str, items: list[tuple[str, dict]]) -> None:
    """导入专用：给一批还没有正文的页面写上正文，成批入库。搜索内容不在这里算，调用方把页面交给 Tx.to_index。"""
    for part in chunks(items, 200):
        docs, texts, links, versions, late, t = [], [], [], [], [], now()
        pages = {p.id: p for p in db.scalars(select(Page).where(Page.id.in_([i for i, _ in part])))}
        for pid, js in part:
            p, state, refs = pages[pid], ydoc.from_json(js), extract_refs(js)
            docs.append({"id": pid, "page_id": pid, "state": state, "updated_at": t, "derived_seq": 0})
            if refs.reminders:  # 少见，走完整的一套
                late.append(pid)
                continue
            texts.append({"page_id": pid, "text": to_text(js).replace("\x00", "")})
            links += [{"source_id": pid, "target_id": x, "kind": "page"} for x in refs.pages if x != pid] + [{"source_id": pid, "target_id": x, "kind": "user"} for x in refs.users]
            versions.append({"id": new_id(), "page_id": pid, "title": p.title, "icon": p.icon, "props": dict(p.props or {}), "state": state, "created_by": actor, "created_at": t})
        for model, rows in ((Doc, docs), (PageText, texts), (PageLink, links), (PageVersion, versions)):
            if rows:
                db.execute(insert(model), rows)
        for pid in late:
            derive(db, pid, actor, quiet=True)


def _snapshot(db, page: Page, state: bytes | None, actor: str | None, force: bool) -> None:
    """每个时间窗口保留一个版本；窗口内持续更新，窗口过后另起新版本。"""
    if not state or not actor:
        return
    last = db.scalars(select(PageVersion).where(PageVersion.page_id == page.id).order_by(PageVersion.created_at.desc()).limit(1)).first()
    window = settings.get(db, "history_interval_min") * MIN
    if last is not None and not force and now() - last.created_at < window and last.created_by == actor:
        last.state, last.title, last.icon, last.props = state, page.title, page.icon, dict(page.props or {})
    elif last is None or last.state != state:
        db.add(PageVersion(id=new_id(), page_id=page.id, title=page.title, icon=page.icon, props=dict(page.props or {}), state=state, created_by=actor, created_at=now()))


def emit_page(db, page: Page, origin: str | None = None) -> None:
    rec, guard = serialize.page(page), {}
    if page.db_id:
        a = Access(db, None)  # 设了条目规则、有隐藏列：推送时逐人判断
        guard = {**({"guard": True} if a.guarded(page.db_id) else {}), **({"mask": page.db_id} if a.secret(page.db_id) else {})}
        events.emit(db, f"db:{page.db_id}", {"type": "records", "pages": [rec], "origin": origin, **guard})
    else:
        events.emit(db, f"ws:{page.workspace_id}", {"type": "records", "pages": [rec], "origin": origin})
    events.emit(db, f"page:{page.id}", {"type": "records", "pages": [rec], "origin": origin, **guard})
