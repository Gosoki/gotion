"""数据库引擎与会话。SQLite 零配置可用；设置 GOTION_DATABASE_URL 即切换到 PostgreSQL。"""
from contextlib import contextmanager

from sqlalchemy import BigInteger, JSON, String, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session

from . import config

JSONType = JSON().with_variant(JSONB(), "postgresql")
Id = String(32)
Ms = BigInteger()
# 排序键必须按字节序比较，PostgreSQL 默认 collation 会乱序
Pos = String(255).with_variant(String(255, collation="C"), "postgresql")


class Base(DeclarativeBase):
    pass


if config.IS_SQLITE:
    engine = create_engine(config.DATABASE_URL, pool_size=20, max_overflow=40, connect_args={"timeout": 30, "check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi, _):
        dbapi.isolation_level = None  # 由下面的 begin 事件显式开启事务
        cur = dbapi.cursor()
        for p in ("journal_mode=WAL", "synchronous=NORMAL", "temp_store=MEMORY", "foreign_keys=ON", "cache_size=-65536", "mmap_size=268435456"):
            cur.execute(f"PRAGMA {p}")
        cur.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        # 写事务一开始就拿写锁，避免读后升级锁时的 SQLITE_BUSY
        conn.exec_driver_sql("BEGIN IMMEDIATE" if conn.get_execution_options().get("write") else "BEGIN")
else:
    engine = create_engine(config.DATABASE_URL, pool_size=20, max_overflow=20, pool_pre_ping=True)

_write_engine = engine.execution_options(write=True)


@contextmanager
def read_session():
    with Session(engine, expire_on_commit=False, autoflush=False) as s:
        yield s


@contextmanager
def write_session():
    """写事务：正常退出提交，异常回滚；提交成功后才派发实时事件。"""
    from . import automations, events

    with Session(_write_engine, expire_on_commit=False) as s:
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
    events.flush(s)
    automations.flush_webhooks(s)


def get_db():
    """FastAPI 依赖：只读会话。"""
    with read_session() as s:
        yield s
