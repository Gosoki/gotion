"""实时事件总线。业务代码在写事务里 emit()，提交成功后才真正派发。

单进程（SQLite）直接投递；PostgreSQL 下经 NOTIFY 送到所有进程（含自己），统一从监听线程收，
因此可以随意增加 worker / 机器，不需要再引入 Redis。

为撑住大流量做了三件事：
- 每个进程由一个发送线程攒批发出，请求不必等它；
- 正文够小就直接放进通知里，放不下的才进 outbox 表；
- 收到通知先看主题有没有人订阅，没有就丢掉，不解析、更不回库。
"""
import base64
import json
import logging
import queue
import threading
import time
from collections.abc import Callable

from . import config
from .util import now

log = logging.getLogger("gotion.events")
INLINE = 7900  # NOTIFY 的载荷必须小于 8000 字节
BATCH = 500
_sink: Callable[[str, dict], None] | None = None
_wanted: Callable[[str], bool] = lambda topic: True
_gap: Callable[[], None] = lambda: None
_pg_ready = threading.Event()
_out: queue.SimpleQueue = queue.SimpleQueue()


def set_sink(fn: Callable[[str, dict], None] | None, wanted: Callable[[str], bool] = lambda topic: True,
             gap: Callable[[], None] = lambda: None) -> None:
    """由实时网关注册。fn：线程安全地把事件交给事件循环；wanted：本进程有没有人关心这个主题；
    gap：和数据库断开过一阵，期间别的进程发的事件收不到了，要让在线的人重新同步。"""
    global _sink, _wanted, _gap
    _sink, _wanted, _gap = fn, wanted, gap


def emit(db, topic: str, payload: dict) -> None:
    db.info.setdefault("events", []).append((topic, payload))


def flush(db) -> None:
    items = db.info.pop("events", None)
    if items:
        publish(items)


def publish(items: list[tuple[str, dict]]) -> None:
    """不会阻塞，事件循环里也能直接调用。"""
    if config.IS_SQLITE:
        if _sink:
            for topic, payload in items:
                _sink(topic, payload)
        return
    for item in items:
        _out.put(item)


def _enc(o):
    if isinstance(o, (bytes, bytearray)):
        return {"$b64": base64.b64encode(o).decode()}
    raise TypeError(type(o))


def _dec(o: dict):
    return base64.b64decode(o["$b64"]) if "$b64" in o else o


def _url() -> str:
    return config.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")


def start() -> None:
    if config.IS_SQLITE:
        return
    threading.Thread(target=_listen, name="pg-listen", daemon=True).start()
    threading.Thread(target=_send, name="pg-notify", daemon=True).start()
    _pg_ready.wait(10)


def _send() -> None:
    import psycopg

    batch: list[tuple[str, str]] = []
    while True:
        try:
            with psycopg.connect(_url(), autocommit=True) as conn:
                # 通知不需要等落盘：进程或数据库崩溃时，断开的客户端重连后本来就会重新同步
                conn.execute("SET synchronous_commit = off")
                while True:
                    if not batch:
                        items = [_out.get()]
                        while len(items) < BATCH and not _out.empty():
                            items.append(_out.get())
                        batch = [(t, json.dumps(p, ensure_ascii=False, separators=(",", ":"), default=_enc)) for t, p in items]
                    _notify(conn, batch)
                    batch = []
        except Exception:
            log.exception("PostgreSQL 事件发送中断，2 秒后重试")
            time.sleep(2)


def _notify(conn, batch: list[tuple[str, str]]) -> None:
    """通知格式：「主题 正文」；放不下的写成「主题 #outbox编号」。"""
    big = [i for i, (t, p) in enumerate(batch) if len(t.encode()) + len(p.encode()) + 1 > INLINE]
    notes = [f"{t} {p}" for t, p in batch]
    for i in big:
        oid = conn.execute("INSERT INTO outbox(payload, created_at) VALUES(%s, %s) RETURNING id", (batch[i][1].encode(), now())).fetchone()[0]
        notes[i] = f"{batch[i][0]} #{oid}"
    conn.execute("SELECT pg_notify('gotion', n) FROM unnest(%s::text[]) WITH ORDINALITY AS x(n, i) ORDER BY i", (notes,))


def _listen() -> None:
    import psycopg

    while True:
        try:
            # notifies() 迭代期间会一直占用该连接，正文必须用另一条连接读取
            # 只收不发的连接，对端悄悄消失时自己察觉不到，靠 keepalive 在一分钟内发现
            with psycopg.connect(_url(), autocommit=True, keepalives_idle=30, keepalives_interval=10, keepalives_count=3) as conn, \
                    psycopg.connect(_url(), autocommit=True) as reader:
                conn.execute("LISTEN gotion")
                if _pg_ready.is_set():  # 不是第一次连上
                    _gap()
                _pg_ready.set()
                for n in conn.notifies():
                    topic, _, body = n.payload.partition(" ")
                    if not _sink or not _wanted(topic):
                        continue
                    if body.startswith("#"):
                        row = reader.execute("SELECT payload FROM outbox WHERE id=%s", (int(body[1:]),)).fetchone()
                        if row is None:
                            continue
                        body = bytes(row[0]).decode()
                    _sink(topic, json.loads(body, object_hook=_dec))
        except Exception:
            log.exception("PostgreSQL 事件监听中断，2 秒后重连")
            time.sleep(2)
