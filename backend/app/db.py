"""数据库引擎与会话。SQLite 零配置可用；设置 GOTION_DATABASE_URL 即切换到 PostgreSQL。"""
import time
from contextlib import contextmanager

import orjson
from sqlalchemy import BigInteger, JSON, String, create_engine, event
from sqlalchemy.exc import DBAPIError, DisconnectionError, OperationalError, TimeoutError as PoolTimeout
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session

from . import config

JSONType = JSON().with_variant(JSONB(), "postgresql")
Id = String(32)
Ms = BigInteger()
# 排序键必须按字节序比较，PostgreSQL 默认 collation 会乱序
Pos = String(255).with_variant(String(255, collation="C"), "postgresql")


def _loads(v):
    return orjson.loads(v) if isinstance(v, (str, bytes)) else v  # SQLite 会把单个数字读成数字而不是字符串


class Base(DeclarativeBase):
    pass


if config.IS_SQLITE:
    engine = create_engine(config.DATABASE_URL, json_deserializer=_loads, pool_size=20, max_overflow=40, connect_args={"timeout": 30, "check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi, _):
        dbapi.isolation_level = None  # 由下面的 begin 事件显式开启事务
        cur = dbapi.cursor()
        for p in ("journal_mode=WAL", "synchronous=NORMAL", "temp_store=MEMORY", "foreign_keys=ON", "cache_size=-65536", "mmap_size=268435456",
                  "journal_size_limit=67108864"):
            cur.execute(f"PRAGMA {p}")
        cur.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        # 写事务一开始就拿写锁，避免读后升级锁时的 SQLITE_BUSY
        conn.exec_driver_sql("BEGIN IMMEDIATE" if conn.get_execution_options().get("write") else "BEGIN")
    _read_engine = engine
else:
    # 请求在 40 个工作线程里执行，每个线程同时最多占一条连接；多出来的留给后台任务
    engine = create_engine(config.DATABASE_URL, json_deserializer=orjson.loads, pool_size=20, max_overflow=30, connect_args={"connect_timeout": 5})
    # 只读会话不开事务：每条语句本来就各取最新快照，省掉 BEGIN / ROLLBACK 两次往返
    _read_engine = engine.execution_options(isolation_level="AUTOCOMMIT")

    @event.listens_for(engine, "checkin")
    def _on_checkin(_, rec):
        rec.info["idle_since"] = time.monotonic()

    @event.listens_for(engine, "checkout")
    def _on_checkout(dbapi, rec, _):
        """闲置久了的连接可能已被对端断开，先探一下；刚用过的不探，省一次往返。"""
        if time.monotonic() - rec.info.get("idle_since", time.monotonic()) > 30:
            try:
                dbapi.execute("SELECT 1")
                dbapi.rollback()
            except Exception as e:
                raise DisconnectionError() from e

_write_engine = engine.execution_options(write=True)


def unavailable(e: DBAPIError | PoolTimeout) -> bool:
    """数据库暂时用不了（重启、断线、锁超时、连接占满、磁盘满），而不是这次请求本身有问题：过一会儿原样重试就行。"""
    if isinstance(e, PoolTimeout) or e.connection_invalidated:
        return True
    if config.IS_SQLITE:
        return any(x in str(e.orig) for x in ("locked", "busy", "full", "unable to open", "disk I/O"))
    if not isinstance(e, OperationalError):
        return False
    state = getattr(e.orig, "sqlstate", None)  # 没有状态码：根本没连上
    return state is None or state[:2] in ("08", "40", "53", "55", "57", "58") and state != "57014"  # 57014 是查询本身超时


@contextmanager
def read_session():
    with Session(_read_engine, expire_on_commit=False, autoflush=False) as s:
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


async def get_db():
    """FastAPI 依赖：只读会话。建和关都不碰数据库，不必为它们各排一次线程池。"""
    with read_session() as s:
        yield s
