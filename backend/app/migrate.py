"""启动时自动升级数据库结构（Alembic）。"""
import logging

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from . import config
from .db import engine

log = logging.getLogger("gotion.migrate")


def _cfg() -> Config:
    c = Config()
    c.set_main_option("script_location", str(config.BACKEND_DIR / "migrations"))
    return c


def _backup_first(cfg: Config) -> None:
    """升级表结构之前先存一份：升级出了问题，还能退回到升级前。"""
    from . import backup
    with engine.connect() as c:
        cur = MigrationContext.configure(c).get_current_revision()
    if cur and cur != ScriptDirectory.from_config(cfg).get_current_head():
        try:
            log.info("数据库要升级，升级前的备份：%s", backup.create())
        except Exception:
            log.exception("升级前没能备份，继续升级")


def upgrade() -> None:
    cfg = _cfg()
    if config.IS_SQLITE:
        _backup_first(cfg)
        command.upgrade(cfg, "head")
        return
    # 多个进程同时启动时，用咨询锁保证只有一个在迁移
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(727274)"))
        try:
            command.upgrade(cfg, "head")
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(727274)"))
