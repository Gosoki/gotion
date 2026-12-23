"""后台任务：到点提醒、定时自动化、发布到期、回收站清理、历史与垃圾回收、补做中断的派生。多进程下靠数据库条件更新避免重复执行。"""
import asyncio
import logging
import re
import time

from sqlalchemy import delete, func, select, text, update
from starlette.concurrency import run_in_threadpool

from . import backup, config, derive, events, fts, settings
from .db import engine, read_session, write_session
from .models import (Activity, AuditEntry, AuthFlow, Automation, CustomEmoji, DbProperty, Doc, DocUpdate, File, Outbox, Page, PagePermission, PageText, PageVersion, PasswordReset, Publish, Reminder, Setting, Throttle, User,
                     UserSession)
from .notify import notify
from .perms import Access, chunks
from .util import now, pos_fill, tz_of

log = logging.getLogger("gotion.jobs")
DAY = 86_400_000


def _each(items, fn, failed=None) -> None:
    """逐条各用一个事务：一条坏数据只影响它自己，不会堵住排在后面的。"""
    for x in items:
        try:
            with write_session() as db:
                fn(db, x)
        except Exception as e:
            log.exception("后台任务 %s 处理 %s 失败", fn.__name__, x)
            if failed:
                with write_session() as db:
                    failed(db, x, e)


def send_reminders() -> None:
    with read_session() as db:
        due = list(db.scalars(select(Reminder.id).where(Reminder.sent_at.is_(None), Reminder.remind_at <= now()).limit(500)))
    _each(due, _remind)


def _remind(db, rid: str) -> None:
    if db.execute(update(Reminder).where(Reminder.id == rid, Reminder.sent_at.is_(None)).values(sent_at=now())).rowcount != 1:
        return
    r = db.get(Reminder, rid)
    p = db.get(Page, r.page_id)
    if p and not p.trashed_at and derive.reminds(Access(db, r.user_id), p.db_id, r.source):
        notify(db, user_id=r.user_id, workspace_id=p.workspace_id, type="verify" if r.source == "verify" else "reminder", page_id=p.id, actor_id=None, data={"title": p.title})


def run_scheduled() -> None:
    from .automations import due
    with read_session() as db:
        autos = [(x.id, x.last_run_at, x.trigger, x.created_by) for x in db.scalars(select(Automation).where(Automation.enabled.is_(True), Automation.trigger["type"].as_string() == "schedule"))]
        tz = {u: tz_of(s) for u, s in db.execute(select(User.id, User.settings).where(User.id.in_({a[3] for a in autos})))} if autos else {}

    def ready(trigger, last, owner) -> bool:
        try:
            return due(trigger, last, tz.get(owner, 0))
        except (TypeError, ValueError, OverflowError):  # 一条配坏了，别的照常
            return False
    _each([(aid, last) for aid, last, trigger, owner in autos if ready(trigger, last, owner)], _run_auto, _auto_failed)


def _run_auto(db, item: tuple) -> None:
    from .automations import execute
    from .ops import Tx
    aid, last = item
    cond = Automation.last_run_at.is_(None) if last is None else Automation.last_run_at == last
    if db.execute(update(Automation).where(Automation.id == aid, cond).values(last_run_at=now())).rowcount != 1:
        return
    x = db.get(Automation, aid)
    host = db.get(Page, x.database_id)
    if host and not host.trashed_at:
        t = Tx(db, host.workspace_id, x.created_by, automated=True)
        execute(t, x, None)
        t.finish()


def _auto_failed(db, item: tuple, e: Exception) -> None:
    # 记为已执行，等下个周期再试；否则每一轮都会重来
    db.execute(update(Automation).where(Automation.id == item[0]).values(last_run_at=now(), last_error=f"{type(e).__name__}: {e}"[:500]))


def unpublish_expired() -> None:
    with read_session() as db:
        ids = list(db.scalars(select(Publish.page_id).where(Publish.expires_at <= now())))
    _each(ids, _unpublish)


def _unpublish(db, pid: str) -> None:
    if db.execute(delete(Publish).where(Publish.page_id == pid, Publish.expires_at <= now())).rowcount != 1:
        return
    db.execute(delete(PagePermission).where(PagePermission.page_id == pid, PagePermission.principal == "public"))
    events.emit(db, f"ws:{db.get(Page, pid).workspace_id}", {"type": "perms"})


def catch_up() -> None:
    """进程异常退出时可能有正文没来得及派生，启动后补上。"""
    with read_session() as db:
        latest = select(DocUpdate.doc_id, func.max(DocUpdate.id).label("m")).group_by(DocUpdate.doc_id).subquery()
        todo = list(db.scalars(select(Doc.id).join(latest, latest.c.doc_id == Doc.id).where(latest.c.m > Doc.derived_seq)))
    _each(todo, _derive)


def _derive(db, doc_id: str) -> None:
    last = db.scalar(select(DocUpdate.user_id).where(DocUpdate.doc_id == doc_id).order_by(DocUpdate.id.desc()).limit(1))
    derive.derive(db, doc_id, last)


def rebuild_index() -> None:
    """搜索索引的格式升级后整体重建。分批进行，期间照常使用，只是还没轮到的页面暂时搜不到。"""
    if config.IS_SQLITE:
        return
    with read_session() as db:
        done = db.get(Setting, "_index")
        if done and done.value == fts.VERSION:
            return
    with engine.connect() as lock:
        if not lock.scalar(text("SELECT pg_try_advisory_lock(727275)")):
            return  # 别的进程正在建
        try:
            after = ""
            while after is not None:
                with write_session() as db:
                    after = _index_batch(db, after)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(727275)"))


def _index_batch(db, after: str) -> str | None:
    pages = list(db.scalars(select(Page).where(Page.id > after).order_by(Page.id).limit(500).with_for_update()))
    if not pages:
        db.merge(Setting(key="_index", value=fts.VERSION))
        return None
    texts = dict(db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_([p.id for p in pages]))).all())
    schemas: dict[str, dict] = {}
    for s in db.scalars(select(DbProperty).where(DbProperty.database_id.in_({p.db_id for p in pages if p.db_id}), DbProperty.deleted_at.is_(None))):
        schemas.setdefault(s.database_id, {})[s.id] = s
    docs: dict[str, list] = {}
    for p in pages:
        body = "\n".join(filter(None, (derive.props_text(p.props or {}, schemas.get(p.db_id, {})), texts.get(p.id))))
        docs.setdefault(p.workspace_id, []).append((p.id, p.title or "", body))
    for ws, items in docs.items():
        fts.index_new(db, ws, items)
    return pages[-1].id


def empty_trash() -> None:
    from .ops import purge
    with write_session() as db:
        days = settings.get(db, "trash_days")
        if days:
            ids = list(db.scalars(select(Page.id).where(Page.trashed_at < now() - days * DAY).limit(500)))
            if ids:
                purge(db, ids)


def expire() -> None:
    t = now()
    with write_session() as db:
        hist = settings.get(db, "history_days")
        if hist:
            db.execute(delete(PageVersion).where(PageVersion.created_at < t - hist * DAY))
        keep = settings.get(db, "audit_days")
        if keep:
            db.execute(delete(AuditEntry).where(AuditEntry.created_at < t - keep * DAY))
        keep = settings.get(db, "activity_days")
        if keep:
            db.execute(delete(Activity).where(Activity.created_at < t - keep * DAY))
        db.execute(delete(UserSession).where(UserSession.expires_at < t))
        db.execute(delete(Throttle).where(Throttle.reset_at < t))
        db.execute(delete(AuthFlow).where(AuthFlow.expires_at < t))
        db.execute(delete(PasswordReset).where(PasswordReset.expires_at < t))
        db.execute(delete(Outbox).where(Outbox.created_at < t - 600_000))


LONG, SHORT = 60, 24  # 排序键超过 LONG 位就整理，把连着的一段都缩回 SHORT 位上下；上限是 200 位（POS_RE）


def tidy_positions() -> None:
    """总往同一个位置插入时，那里的排序键会越来越长（约每六次一位），到了上限就插不进去。平时把它们缩短，顺序不变。"""
    with read_session() as db:
        spots = set(db.execute(select(Page.workspace_id, Page.parent_id, Page.db_id).where(func.length(Page.position) > LONG)).all())
    _each(spots, _tidy)


def _tidy(db, spot) -> None:
    from .ops import Tx
    ws, parent, did = spot
    rows = db.execute(select(Page.id, Page.position, Page.created_by).where(Page.workspace_id == ws, Page.parent_id.is_(None) if parent is None else Page.parent_id == parent,
                                                                            Page.db_id.is_(None) if did is None else Page.db_id == did).order_by(Page.position, Page.id)).all()
    new, i = {}, 0
    while i < len(rows):
        j = i
        while j < len(rows) and len(rows[j].position) > SHORT:
            j += 1
        if any(len(r.position) > LONG for r in rows[i:j]):
            keys = pos_fill(j - i, rows[i - 1].position if i else None, rows[j].position if j < len(rows) else None)
            new |= {r.id: k for r, k in zip(rows[i:j], keys)}
        i = max(j, i + 1)
    t = Tx(db, ws, rows[0].created_by, automated=True)
    t.prefetch(new)
    for pid, k in new.items():
        p = t._pages.get(pid)
        if p:
            p.position = k
            t.touch(p, stamp=False)
    t.finish()


ID = re.compile(rb"(?=([0-9a-f]{32}))")  # 前瞻写法：紧挨着别的十六进制字符时也不会错过


def _mentioned(db, ws: str, want: set[bytes], after: int | None = None) -> set[bytes]:
    """这些附件 id 里，工作区的哪些地方还在提到。after 不为空时只看编号更大的正文增量。"""
    from sqlalchemy import String, cast, or_
    hit: set[bytes] = set()
    path = "/api/files/"
    props = cast(Page.props, String)
    texts = [select(Page.cover, Page.icon, props).where(Page.workspace_id == ws, or_(Page.cover.contains(path), Page.icon.contains(path), props.contains(path))), select(CustomEmoji.url).where(CustomEmoji.workspace_id == ws)]
    updates = select(DocUpdate.data).join(Doc, Doc.id == DocUpdate.doc_id).join(Page, Page.id == Doc.page_id).where(Page.workspace_id == ws)
    states = select(Doc.state).join(Page, Page.id == Doc.page_id).where(Page.workspace_id == ws, Doc.state.is_not(None))
    bodies = [states, updates] if after is None else [states.where(Doc.derived_seq > after), updates.where(DocUpdate.id > after)]  # 新增量可能已经并进快照
    for q in texts + bodies:
        for row in db.execute(q.execution_options(yield_per=50)):
            for v in row:
                if v:
                    hit |= want.intersection(ID.findall(v if isinstance(v, bytes) else v.encode()))
    return hit


def sweep_files() -> None:
    """所属页面已彻底删除的文件：确认同工作区内没有任何地方仍在引用，才删除实体。"""
    with read_session() as db:
        todo: dict[str, list[str]] = {}
        for fid, ws in db.execute(select(File.id, File.workspace_id).where(File.page_id == "purged").limit(5000)):
            todo.setdefault(ws, []).append(fid)
    for ws, ids in todo.items():
        # 通读一遍正文可能要几秒：不占着写锁做，读完再用很短的事务删，删之前补看这期间新写的
        with read_session() as db:
            if not config.IS_SQLITE:
                db.connection(execution_options={"isolation_level": "READ COMMITTED"})  # 边读边取要在事务里
            seen = db.scalar(select(func.max(DocUpdate.id))) or 0
            used = _mentioned(db, ws, {i.encode() for i in ids})
        for part in chunks(ids, 200):
            with write_session() as db:
                keep = {i.decode() for i in used | _mentioned(db, ws, {i.encode() for i in part}, seen)}
                gone = []
                for f in db.scalars(select(File).where(File.id.in_(part), File.page_id == "purged")):
                    if f.id in keep:
                        f.page_id = None
                    else:
                        gone.append(f.sha256)
                        db.delete(f)
                db.flush()
                for sha in set(gone) - set(db.scalars(select(File.sha256).where(File.sha256.in_(gone)))):
                    backup.discard(sha)


def thin_history() -> None:
    """很久以前的历史版本每页每天只留最后一个：每个版本都是一整份正文，全留着几个月就能攒到几百 MB。"""
    with read_session() as db:
        days = settings.get(db, "history_full_days")
        if not days:
            return
        day = (PageVersion.created_at + time.localtime().tm_gmtoff * 1000) // DAY
        nth = func.row_number().over(partition_by=(PageVersion.page_id, day), order_by=(PageVersion.created_at.desc(), PageVersion.id.desc())).label("nth")
        q = select(PageVersion.id, nth).where(PageVersion.created_at < now() - days * DAY).subquery()
        extra = list(db.scalars(select(q.c.id).where(q.c.nth > 1)))
    for part in chunks(extra, 200):
        with write_session() as db:
            db.execute(delete(PageVersion).where(PageVersion.id.in_(part)))


async def loop() -> None:
    tick = 0
    await _safe(catch_up)
    while True:
        await _safe(send_reminders)
        await _safe(run_scheduled)
        await _safe(unpublish_expired)
        if tick % 180 == 0:  # 每小时
            for fn in (backup.daily, rebuild_index, empty_trash, expire, sweep_files, backup.release):
                await _safe(fn)
        if tick % 4320 == 0:  # 每天
            await _safe(tidy_positions)
            await _safe(thin_history)
        tick += 1
        await asyncio.sleep(20)


async def _safe(fn) -> None:
    try:
        await run_in_threadpool(fn)
    except Exception:
        log.exception("后台任务 %s 失败", fn.__name__)
