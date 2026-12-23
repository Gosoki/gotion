"""WebSocket 网关：正文 CRDT 同步、在线状态、记录变更推送。

文本帧 = JSON 控制消息；二进制帧 = [类型 1 字节][文档 id 32 字节][载荷]。
"""
import asyncio
import json
import logging
import random
import time

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import derive, events, ydoc
from .db import read_session, write_session
from .errors import ApiError
from .models import Doc, Member, Page, User, UserSession
from .perms import COMMENT, CONTENT, NONE, ROLE_NAMES, VIEW, Access, chunks
from .util import now, valid_id

log = logging.getLogger("gotion.realtime")

SYNC, UPDATE, AWARENESS, LEAVE, VECTOR, DENIED, ACK, BIND = 1, 2, 3, 4, 5, 6, 7, 8
MAX_FRAME = 32 * 1024 * 1024
DERIVE_IDLE, DERIVE_MAX = 1.2, 6.0
SESSION_CHECK = 60  # 每隔多少秒复核一遍所有连接的登录状态（登录过期没有事件可等）


class Conn:
    __slots__ = ("ws", "user_id", "session_id", "id", "topics", "workspace_id", "docs", "queue", "visible", "last_seen")

    def __init__(self, ws: WebSocket, user_id: str, session_id: str, workspace_id: str, cid: str):
        self.ws, self.user_id, self.session_id, self.workspace_id, self.id = ws, user_id, session_id, workspace_id, cid
        self.topics: set[str] = set()
        self.docs: dict[str, tuple[str, int]] = {}  # doc_id -> (page_id, role)
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self.visible: dict[str, bool] = {}
        self.last_seen = time.monotonic()

    def send(self, msg) -> None:
        try:
            self.queue.put_nowait(msg)
        except asyncio.QueueFull:  # 对端长期不读：断开，让它重连后重新同步
            self.kick(4008)

    def kick(self, code: int) -> None:
        async def close():
            try:
                await self.ws.close(code)
            except RuntimeError:  # 已经在关闭
                pass
        asyncio.ensure_future(close())


def _live(a: Access, pid: str) -> bool:
    """实时通道给不给看，和打开页面的接口一致：移进回收站的只有能恢复的人还看得到；
    从公开链接进来的外人只有能评论的才接进来（里面有内部讨论和没采纳的建议），只能看的走只读快照。"""
    r = a.role(pid)
    return (r >= CONTENT or not a.trashed(pid)) and (r >= COMMENT or not a.outsider(pid))


class Hub:
    def __init__(self):
        self.topics: dict[str, set[Conn]] = {}
        self.conns: set[Conn] = set()
        self.dirty: dict[str, list] = {}  # doc_id -> [首次变更时刻, 最近变更时刻, 最后编辑者]
        self.loop: asyncio.AbstractEventLoop | None = None
        self._tasks: list[asyncio.Task] = []

    # ── 生命周期 ──
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        events.set_sink(lambda topic, payload: self.loop.call_soon_threadsafe(self.dispatch, topic, payload),
                        lambda topic: topic in self.topics or topic.startswith("ws:") and f"perm:{topic[3:]}" in self.topics,
                        lambda: self.loop.call_soon_threadsafe(self.resync))
        self._tasks = [asyncio.create_task(self._derive_loop()), asyncio.create_task(self._session_loop())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        events.set_sink(None)
        for doc_id in list(self.dirty):
            await self._derive(doc_id, self.dirty.pop(doc_id)[2])

    def resync(self) -> None:
        """漏收过事件：断开所有人，前端重连时会重新拉取，权限也重新核对。人多时错开，免得一起涌回来。"""
        spread = len(self.conns) / 1000
        for c in list(self.conns):
            self.loop.call_later(random.random() * spread, c.kick, 1012)

    # ── 投递 ──
    def join(self, c: Conn, topic: str) -> None:
        c.topics.add(topic)
        self.topics.setdefault(topic, set()).add(c)

    def leave(self, c: Conn, topic: str) -> None:
        c.topics.discard(topic)
        s = self.topics.get(topic)
        if s:
            s.discard(c)
            if not s:
                del self.topics[topic]

    def dispatch(self, topic: str, payload: dict) -> None:
        if payload.get("type") == "perms":
            # 从别的工作区连进来、但打开着这里页面的连接也要重算
            targets = self.topics.get(topic, set()) | self.topics.get("perm:" + topic[3:], set())
            asyncio.ensure_future(self._perms_changed(topic, payload, list(targets)))
            return
        targets = self.topics.get(topic)
        if not targets:
            return
        if payload.get("type") == "session":
            asyncio.ensure_future(self._check_sessions(list(targets)))
            return
        if payload.get("type") == "recheck":  # 有人不再负责某些条目：只复核这几个人打开着的页面，不通知前端
            who = set(payload["users"])
            asyncio.ensure_future(self._recheck([c for c in targets | self.topics.get("perm:" + topic[3:], set()) if c.user_id in who]))
            return
        if payload.get("type") == "removed":
            asyncio.ensure_future(self._recheck(list(targets)))
        if payload.get("type") == "doc":
            frame = bytes([payload["kind"]]) + payload["doc"].encode() + payload["data"]
            for c in list(targets):
                if c.id != payload.get("origin"):
                    c.send(frame)
            return
        # 页面树按人过滤；数据库里关闭了继承的行、隐藏的列也一样，不能因为订阅了整张表就全推过去
        if topic.startswith("ws:") or payload.get("guard") or payload.get("mask") or any(p.get("inherit") is False for p in payload.get("pages") or ()):
            asyncio.ensure_future(self._dispatch_filtered(topic, payload, list(targets)))
            return
        text = json.dumps({**payload, "topic": topic}, ensure_ascii=False)
        for c in list(targets):
            if not payload.get("origin") or c.id != payload["origin"]:
                c.send(text)

    async def _perms_changed(self, topic: str, payload: dict, targets: list[Conn]) -> None:
        for c in targets:
            c.visible.clear()
        await self._recheck(targets)
        text = json.dumps({**payload, "topic": topic}, ensure_ascii=False)
        for c in targets:
            c.send(text)

    async def _check_sessions(self, targets: list[Conn]) -> None:
        """登出、改密码、停用账号、登录过期、被移出工作区：对应的连接立即断开。"""
        def check():
            with read_session() as db:
                users = {c.user_id for c in targets}
                live, members = set(), set()
                for part in chunks({c.session_id for c in targets}):
                    live |= set(db.scalars(select(UserSession.id).join(User, User.id == UserSession.user_id).where(UserSession.id.in_(part), UserSession.expires_at > now(), User.disabled_at.is_(None))))
                for part in chunks(users):
                    members |= {tuple(r) for r in db.execute(select(Member.user_id, Member.workspace_id).where(Member.user_id.in_(part)))}
                return live, members
        if targets:
            live, members = await run_in_threadpool(check)
            for c in targets:
                if c.session_id not in live or (c.user_id, c.workspace_id) not in members:
                    c.kick(4401)

    async def _session_loop(self) -> None:
        while True:
            await asyncio.sleep(SESSION_CHECK)
            try:
                await self._check_sessions(list(self.conns))
            except Exception:
                log.exception("复核登录状态失败")

    async def _dispatch_filtered(self, topic: str, payload: dict, targets: list[Conn]) -> None:
        """只推给有权看到该页面的连接；数据库里看不到的行，告诉对方移除（可能刚被收回权限）。"""
        pages, mask = payload.get("pages"), payload.pop("mask", None)
        if mask:  # 有隐藏列：看得到的人和看不到的人分两批发
            targets = await self._send_masked(topic, payload, targets, mask)
        if not pages:
            text = json.dumps({**payload, "topic": topic}, ensure_ascii=False)
            for c in targets:
                if not payload.get("origin") or c.id != payload["origin"]:
                    c.send(text)
            return
        ids = [p["id"] for p in pages]
        guard, need, roles = bool(payload.pop("guard", None)), {}, {}
        for c in targets:
            if guard or any(i not in c.visible for i in ids):  # 受条目规则约束的行，可见与否随内容变，不能用上次的结论
                need.setdefault(c.user_id, []).append(c)
        if need:
            def check():
                with read_session() as db:
                    out = {}
                    for uid in need:
                        a = Access(db, uid)
                        a.preload(ids)
                        out[uid] = {i: a.role(i) for i in ids}
                    return out
            roles = await run_in_threadpool(check)
            for uid, cs in need.items():
                for c in cs:
                    c.visible.update({i: r > NONE for i, r in roles[uid].items()})
        for c in targets:
            if payload.get("origin") and c.id == payload["origin"]:
                continue
            seen = [p for p in pages if c.visible.get(p["id"])]
            gone = [] if topic.startswith("ws:") else [p["id"] for p in pages if not c.visible.get(p["id"])]
            if seen or gone:
                mine = {"roles": {p["id"]: ROLE_NAMES[roles[c.user_id][p["id"]]] for p in seen}} if guard else {}
                c.send(json.dumps({**payload, "pages": seen, "topic": topic, **mine, **({"purged": [*(payload.get("purged") or []), *gone]} if gone else {})}, ensure_ascii=False))

    async def _send_masked(self, topic: str, payload: dict, targets: list[Conn], did: str) -> list[Conn]:
        """给看不到某些列的人单独发一份去掉这些列的，返回剩下看得到全部的人。"""
        def check():
            with read_session() as db:
                return {uid: frozenset(Access(db, uid).hidden(did)) for uid in {c.user_id for c in targets}}
        hide, groups = await run_in_threadpool(check), {}
        for c in targets:
            groups.setdefault(hide[c.user_id], []).append(c)
        for cols, cs in groups.items():
            if cols and payload.get("prop") not in cols:  # 讨论挂在隐藏的列上：整条不发
                cut = {k: [{**p, "props": {a: b for a, b in p["props"].items() if a not in cols}} if p.get("props") else p for p in v] if k == "pages"
                       else [p for p in v if p["id"] not in cols] if k == "props" else v for k, v in payload.items()}
                await self._dispatch_filtered(topic, cut, cs)
        return groups.get(frozenset(), [])

    async def _recheck(self, targets: list[Conn]) -> None:
        """权限变更后，立刻重算已打开文档与数据库订阅的访问级别。"""
        def check(uid, docs, dbs):
            with read_session() as db:
                a = Access(db, uid)
                level = lambda p: a.role(p) if _live(a, p) else NONE  # noqa: E731
                return {d: level(p) for d, p in docs.items()}, {t: level(t.split(":", 1)[1]) for t in dbs}
        for c in targets:
            docs = {d: p for d, (p, _) in c.docs.items()}
            dbs = [t for t in c.topics if t.startswith(("db:", "page:"))]
            if not docs and not dbs:
                continue
            roles, tops = await run_in_threadpool(check, c.user_id, docs, dbs)
            for d, r in roles.items():
                if r == NONE:
                    c.docs.pop(d, None)
                    self.leave(c, f"doc:{d}")
                    c.send(bytes([DENIED]) + d.encode() + b"none")
                elif d in c.docs and c.docs[d][1] != r:
                    c.docs[d] = (c.docs[d][0], r)
                    c.send(bytes([DENIED]) + d.encode() + (b"write" if r >= CONTENT else b"read"))
            for t, r in tops.items():
                if r == NONE:
                    self.leave(c, t)

    # ── 连接 ──
    async def handle(self, ws: WebSocket, user_id: str, session_id: str, workspace_id: str, cid: str) -> None:
        c = Conn(ws, user_id, session_id, workspace_id, cid)
        self.conns.add(c)
        self.join(c, f"ws:{workspace_id}")
        self.join(c, f"user:{user_id}")
        sender = asyncio.create_task(self._sender(c))
        try:
            while True:
                m = await ws.receive()
                if m["type"] == "websocket.disconnect":
                    break
                c.last_seen = time.monotonic()
                if m.get("bytes") is not None:
                    await self._binary(c, m["bytes"])
                elif m.get("text"):
                    await self._text(c, m["text"])
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            self.conns.discard(c)
            for d in list(c.docs):
                self._announce_leave(c, d)
            for t in list(c.topics):
                self.leave(c, t)

    async def _sender(self, c: Conn) -> None:
        try:
            while True:
                m = await c.queue.get()
                if isinstance(m, bytes):
                    await c.ws.send_bytes(m)
                else:
                    await c.ws.send_text(m)
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def _text(self, c: Conn, raw: str) -> None:
        try:
            m = json.loads(raw)
        except ValueError:
            return
        t = m.get("t")
        if t == "ping":
            c.send('{"type":"pong"}')
        elif t == "sub" and isinstance(m.get("topic"), str):
            kind, _, pid = m["topic"].partition(":")
            if kind not in ("db", "page") or not valid_id(pid) or len(c.topics) > 2000:
                return
            def check():
                with read_session() as db:
                    a = Access(db, c.user_id)
                    ok = a.role(pid) >= VIEW and _live(a, pid) and (not a.outsider(pid) or kind == "page")
                    return a.node(pid).workspace_id if ok else None
            home = await run_in_threadpool(check)
            if home:
                self.join(c, f"perm:{home}")
                self.join(c, m["topic"])
        elif t == "unsub" and isinstance(m.get("topic"), str) and m["topic"].startswith(("db:", "page:")):
            self.leave(c, m["topic"])

    async def _binary(self, c: Conn, frame: bytes) -> None:
        if len(frame) < 33 or len(frame) > MAX_FRAME:
            return
        kind, doc_id, data = frame[0], frame[1:33].decode("ascii", "ignore"), frame[33:]
        if not valid_id(doc_id):
            return
        head = doc_id.encode()
        if kind == BIND:
            page_id = data.decode("ascii", "ignore")
            if not valid_id(page_id):
                return

            def bind():
                with read_session() as db:
                    # 归属只在新建时写一次，之后不能改挂到别的页面来绕过权限
                    if db.get(Doc, doc_id) or db.get(Page, doc_id) or Access(db, c.user_id).role(page_id) < CONTENT:
                        return
                with write_session() as db:
                    ydoc.ensure_doc(db, doc_id, page_id)
            await run_in_threadpool(bind)
        elif kind == SYNC:
            def allowed():
                with read_session() as db:
                    d = db.get(Doc, doc_id)
                    page_id = d.page_id if d else doc_id
                    a = Access(db, c.user_id)
                    role = a.role(page_id) if _live(a, page_id) else NONE
                    return page_id, role, a.node(page_id).workspace_id if role >= VIEW else None

            def load():
                with read_session() as db:
                    a = Access(db, c.user_id)
                    return a.role(page_id) if _live(a, page_id) else NONE, ydoc.load_state(db, doc_id)
            page_id, role, home = await run_in_threadpool(allowed)
            if role >= VIEW:
                # 确认有权限才订阅；订阅之后再读正文（并复查一次权限），两者之间到达的增量就不会丢
                self.join(c, f"perm:{home}")
                self.join(c, f"doc:{doc_id}")
                c.docs[doc_id] = (page_id, role)
                role, state = await run_in_threadpool(load)
            if role < VIEW:
                c.docs.pop(doc_id, None)
                self.leave(c, f"doc:{doc_id}")
                c.send(bytes([DENIED]) + head + b"none")
                return
            c.docs[doc_id] = (page_id, role)
            c.send(bytes([DENIED]) + head + (b"write" if role >= CONTENT else b"read"))
            c.send(bytes([SYNC]) + head + ydoc.diff(state, data))
            c.send(bytes([VECTOR]) + head + ydoc.vector(state))
        elif kind == UPDATE:
            info = c.docs.get(doc_id)
            if info is None or info[1] < CONTENT:
                c.send(bytes([DENIED]) + head + (b"read" if info else b"none"))
                return
            page_id = info[0]

            def save():
                if not ydoc.valid_update(data):
                    log.warning("丢弃无法解析的正文增量 doc=%s user=%s", doc_id, c.user_id)
                    return False
                with write_session() as db:
                    if db.scalar(select(Doc.page_id).where(Doc.id == doc_id)) != page_id:  # 第一次写正文
                        if db.get(Page, page_id) is None:
                            return False
                        ydoc.ensure_doc(db, doc_id, page_id)
                    ydoc.append_update(db, doc_id, data, c.user_id)
                    events.emit(db, f"doc:{doc_id}", {"type": "doc", "kind": UPDATE, "doc": doc_id, "data": data, "origin": c.id})
                    return True
            if await run_in_threadpool(save):
                c.send(bytes([ACK]) + head)
                t = time.monotonic()
                entry = self.dirty.setdefault(doc_id, [t, t, c.user_id])
                entry[1], entry[2] = t, c.user_id
        elif kind == AWARENESS:
            if doc_id in c.docs and len(data) < 20_000:
                payload = {"type": "doc", "kind": AWARENESS, "doc": doc_id, "data": data, "origin": c.id}
                events.publish([(f"doc:{doc_id}", payload)])
        elif kind == LEAVE:
            self._announce_leave(c, doc_id)
            c.docs.pop(doc_id, None)
            self.leave(c, f"doc:{doc_id}")

    def _announce_leave(self, c: Conn, doc_id: str) -> None:
        payload = {"type": "doc", "kind": LEAVE, "doc": doc_id, "data": c.id.encode(), "origin": c.id}
        events.publish([(f"doc:{doc_id}", payload)])

    # ── 派生 ──
    async def _derive_loop(self) -> None:
        while True:
            await asyncio.sleep(0.4)
            t = time.monotonic()
            for doc_id, (first, last, user) in list(self.dirty.items()):
                if t - last >= DERIVE_IDLE or t - first >= DERIVE_MAX:
                    self.dirty.pop(doc_id, None)
                    await self._derive(doc_id, user)

    async def _derive(self, doc_id: str, user: str | None) -> None:
        def work():
            with write_session() as db:
                derive.derive(db, doc_id, user)
        try:
            await run_in_threadpool(work)
        except ApiError:
            pass
        except Exception:
            log.exception("正文派生失败 doc=%s", doc_id)


hub = Hub()
