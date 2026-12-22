"""实时事件总线。业务代码在写事务里 emit()，提交成功后才真正派发。

单进程（SQLite）直接投递；PostgreSQL 下写入 outbox 并 NOTIFY，所有进程（含自己）统一从监听线程收，
因此可以随意增加 worker / 机器，不需要再引入 Redis。
"""
import base64
import json
import logging
import threading
import time
from collections.abc import Callable

from . import config
from .util import now

log = logging.getLogger("gotion.events")
_sink: Callable[[str, dict], None] | None = None
_pg_ready = threading.Event()


def set_sink(fn: Callable[[str, dict], None] | None) -> None:
    """由实时网关注册：线程安全地把事件交给事件循环。"""
    global _sink
    _sink = fn


def emit(db, topic: str, payload: dict) -> None:
    db.info.setdefault("events", []).append((topic, payload))


def flush(db) -> None:
    items = db.info.pop("events", None)
    if items:
        publish(items)


def publish(items: list[tuple[str, dict]]) -> None:
    if config.IS_SQLITE:
        if _sink:
            for topic, payload in items:
                _sink(topic, payload)
        return
    from sqlalchemy import insert, text

    from .db import engine
    from .models import Outbox

    with engine.begin() as conn:
        for topic, payload in items:
            data = json.dumps([topic, payload], ensure_ascii=False, default=_enc).encode()
            oid = conn.execute(insert(Outbox).values(payload=data, created_at=now()).returning(Outbox.id)).scalar()
            conn.execute(text("SELECT pg_notify('gotion', :i)"), {"i": str(oid)})


def _enc(o):
    if isinstance(o, (bytes, bytearray)):
        return {"$b64": base64.b64encode(o).decode()}
    raise TypeError(type(o))


def _dec(o: dict):
    return base64.b64decode(o["$b64"]) if "$b64" in o else o


def start_listener() -> None:
    if config.IS_SQLITE:
        return
    threading.Thread(target=_listen, name="pg-listen", daemon=True).start()
    _pg_ready.wait(10)


def _listen() -> None:
    import psycopg

    url = config.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
    while True:
        try:
            # notifies() 迭代期间会一直占用该连接，正文必须用另一条连接读取
            with psycopg.connect(url, autocommit=True) as conn, psycopg.connect(url, autocommit=True) as reader:
                conn.execute("LISTEN gotion")
                _pg_ready.set()
                for n in conn.notifies():
                    row = reader.execute("SELECT payload FROM outbox WHERE id=%s", (int(n.payload),)).fetchone()
                    if row and _sink:
                        topic, payload = json.loads(bytes(row[0]), object_hook=_dec)
                        _sink(topic, payload)
        except Exception:
            log.exception("PostgreSQL 事件监听中断，2 秒后重连")
            time.sleep(2)
