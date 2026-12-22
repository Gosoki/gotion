"""启动时自动升级数据库结构（Alembic）。"""
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from . import config
from .db import engine


def _cfg() -> Config:
    c = Config()
    c.set_main_option("script_location", str(config.BACKEND_DIR / "migrations"))
    return c


def upgrade() -> None:
    cfg = _cfg()
    if config.IS_SQLITE:
        command.upgrade(cfg, "head")
        return
    # 多个进程同时启动时，用咨询锁保证只有一个在迁移
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(727274)"))
        try:
            command.upgrade(cfg, "head")
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(727274)"))
