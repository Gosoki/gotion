"""自动备份（SQLite）：每天把数据库完整复制一份，运行中也能做。PostgreSQL 有自己的一套工具，这里不插手。

附件按内容命名、写好后不再变，所以不必每天重抄：备份目录在别处时只补上新增的；彻底删除的附件，等提到它的备份都过期了才真正删掉。
"""
import logging
import os
import re
import shutil
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from . import files, settings
from .config import BACKUP_DIR, DATA_DIR, IS_SQLITE
from .db import engine, read_session, write_session
from .errors import ApiError
from .models import File, Setting
from .util import now

log = logging.getLogger("gotion.backup")
DAY = 86_400_000
STATUS = "_backup"  # 最近一次的结果，给管理面板看
NAME = re.compile(r"gotion-(\d{8}-\d{6})\.db")
HELD = BACKUP_DIR / "held"  # 空文件，名字是附件的哈希，修改时间就是被删除的时间
# 备份目录是另外指定的（多半在另一块盘上）：连附件一起放过去，那边自己就是完整的一份
MIRROR = None if BACKUP_DIR.is_relative_to(DATA_DIR) else BACKUP_DIR / "files"
_busy = threading.Lock()


class NoSpace(OSError):
    """参数：需要的和剩下的字节数。"""


def entries() -> list[dict]:
    """现有的备份，新的在前。"""
    out = []
    for f in BACKUP_DIR.glob("gotion-*.db"):
        if m := NAME.fullmatch(f.name):
            out.append({"name": f.name, "at": int(datetime.strptime(m[1], "%Y%m%d-%H%M%S").timestamp() * 1000), "size": f.stat().st_size})
    return sorted(out, key=lambda x: x["name"], reverse=True)


def check(path: Path) -> None:
    """能完整读出来才算数。"""
    with closing(sqlite3.connect(path)) as c:
        bad = [r[0] for r in c.execute("PRAGMA quick_check(3)")]
    if bad != ["ok"]:
        raise ValueError("; ".join(bad))


def create() -> Path:
    """复制数据库并检查，全部通过才改成正式的名字；中途失败不会留下看着像备份的半成品。"""
    src = Path(engine.url.database)
    with _busy:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        size, free = src.stat().st_size, shutil.disk_usage(BACKUP_DIR).free
        need = int(size * 1.2) + 50 * 1048576
        if free < need:
            raise NoSpace(need, free)
        out = BACKUP_DIR / f"gotion-{datetime.now():%Y%m%d-%H%M%S}.db"
        tmp = out.with_suffix(".part")
        try:
            tmp.unlink(missing_ok=True)
            with closing(sqlite3.connect(src, timeout=30)) as a, closing(sqlite3.connect(tmp)) as b:
                a.backup(b)
                b.execute("PRAGMA journal_mode=DELETE")  # 只剩一个文件，直接复制走也是完整的
            check(tmp)
            with open(tmp, "rb+") as f:
                os.fsync(f.fileno())
            os.replace(tmp, out)
        finally:
            for x in ("", "-wal", "-shm"):
                tmp.with_name(tmp.name + x).unlink(missing_ok=True)
        return out


def run() -> None:
    """备份一次，补上新增的附件，清掉过期的，并记下结果。"""
    error = space = None
    try:
        create()
        if MIRROR:
            _mirror()
        _prune()
    except Exception as e:
        log.exception("备份失败")
        error = f"{type(e).__name__}: {e}"[:300]
        space = list(e.args) if isinstance(e, NoSpace) else None
    with write_session() as db:
        db.merge(Setting(key=STATUS, value={"at": now(), "error": error, "space": space}))
    if error:
        raise ApiError(500, "backup_no_space" if space else "backup_failed", error)


def daily() -> None:
    if not IS_SQLITE:
        return
    with read_session() as db:
        on = settings.get(db, "backup_days")
    last = next((x["at"] for x in entries()), 0)
    if on and now() - last > DAY - 1_800_000:  # 每小时看一次，留半小时余量，免得每天往后挪
        run()


def _mirror() -> None:
    with read_session() as db:
        for sha in db.scalars(select(File.sha256).distinct()).all():
            src, dst = files.blob_path(sha), MIRROR / sha[:2] / sha
            if src.exists() and not dst.exists():
                _copy(src, dst)


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _prune() -> None:
    with read_session() as db:
        days = settings.get(db, "backup_days")
    # 过期的才删，而且最近 days 份总是留着：机器关了一个月再开，不会把旧备份一下子清光
    for x in entries()[days:] if days else []:
        if x["at"] < now() - days * DAY:
            (BACKUP_DIR / x["name"]).unlink(missing_ok=True)


def discard(sha: str) -> None:
    """附件已经没有任何地方在用。还有备份时先记下来，不然恢复到昨天，昨天的图片却没了。"""
    if IS_SQLITE and entries():
        HELD.mkdir(parents=True, exist_ok=True)
        (HELD / sha).touch()
    else:
        files.remove(sha)


def release() -> None:
    """删掉已经没有备份会用到的附件。"""
    if not HELD.exists():
        return
    oldest = min((x["at"] for x in entries()), default=None)
    for mark in list(HELD.iterdir()):
        if oldest is not None and oldest <= mark.stat().st_mtime * 1000 + 1000:
            continue
        with write_session() as db:
            if not db.scalar(select(File.id).where(File.sha256 == mark.name).limit(1)):  # 期间可能又上传了同样的内容，或者恢复了备份
                files.remove(mark.name)
                if MIRROR:
                    (MIRROR / mark.name[:2] / mark.name).unlink(missing_ok=True)
        mark.unlink(missing_ok=True)


def restore(src: Path) -> str:
    """把数据库换成某一份备份（python main.py restore 文件）。必须先停掉服务；现在的数据会先备份一份，反悔还能换回来。"""
    if not IS_SQLITE:
        return "现在用的是 PostgreSQL，请用 pg_restore 或 psql 恢复"
    if not src.is_file():
        return f"没有这个文件：{src}"
    try:
        check(src)
        with closing(sqlite3.connect(src)) as c:
            c.execute("SELECT version_num FROM alembic_version").fetchone()
            shas = [r[0] for r in c.execute("SELECT DISTINCT sha256 FROM files")]
    except (sqlite3.Error, ValueError) as e:
        return f"这个文件不是完好的 Gotion 备份：{e}"
    cur, note = Path(engine.url.database), ""
    if cur.exists():
        try:
            with closing(sqlite3.connect(cur, timeout=1)) as c:
                c.execute("PRAGMA locking_mode=EXCLUSIVE")
                c.execute("BEGIN EXCLUSIVE")
                c.rollback()
        except sqlite3.OperationalError as e:
            if "locked" in str(e):
                return "Gotion 还在运行，请先停掉再恢复"
        except sqlite3.DatabaseError:
            pass  # 已经损坏，正是要恢复的理由
        try:
            note = f"\n恢复前的数据存成了 {create()}"
        except (sqlite3.Error, ValueError):
            aside = cur.with_name(f"{cur.name}.broken-{datetime.now():%Y%m%d-%H%M%S}")
            shutil.copyfile(cur, aside)
            note = f"\n原来的数据库读不完整，原样留在 {aside}"
    tmp = cur.with_name(cur.name + ".part")
    shutil.copyfile(src, tmp)
    for x in ("-wal", "-shm"):  # 旧日志不能留给新文件，否则会被当成它的一部分写进去
        cur.with_name(cur.name + x).unlink(missing_ok=True)
    os.replace(tmp, cur)
    lost = 0
    for sha in shas:
        if not files.blob_path(sha).exists():
            other = src.parent / "files" / sha[:2] / sha
            if other.exists():
                _copy(other, files.blob_path(sha))
            else:
                lost += 1
    return f"已恢复到 {src.name}，现在可以启动 Gotion。开着的网页请刷新一次" + (f"\n有 {lost} 个附件找不到原文件" if lost else "") + note
