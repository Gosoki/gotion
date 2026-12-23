"""数据库自动化：触发器 + 动作。由自动化产生的修改不会再次触发自动化，杜绝死循环。"""
import json
import logging
import re
import threading
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import select, update

from . import net, settings
from .errors import ApiError
from .models import Automation, DbProperty, Member, Page, User
from .notify import notify
from .perms import CONTENT, EDIT, VIEW
from .util import new_id, now, tz_of
from .values import OptionPool, from_plain, to_plain

log = logging.getLogger("gotion.automations")
VAR = re.compile(r"\{\{([^{}]{1,200})\}\}")
BROKEN = (ApiError, LookupError, TypeError, ValueError, AttributeError, ArithmeticError)  # 自动化配错了会抛的
MAX_EDIT = 2000  # 一次最多改这么多条，防止一条自动化把服务拖住


def run_triggers(tx) -> None:
    db_ids = {p.db_id for _, p, _ in tx.triggers if p.db_id}
    if not db_ids:
        return
    autos = list(tx.db.scalars(select(Automation).where(Automation.database_id.in_(db_ids), Automation.enabled.is_(True))))
    if not autos:
        return
    done = set()
    for kind, page, diff in list(tx.triggers):
        for a in autos:
            if a.database_id != page.db_id or (a.id, page.id) in done or not any(_matches(t, kind, diff) for t in [a.trigger, *(a.trigger.get("or") or [])]):
                continue
            try:
                if not hits(page, a.trigger.get("where"), tx.schema(page.db_id)):
                    continue
            except BROKEN as e:  # 条件写坏了：记在这条自动化上，别连累正在保存的人
                a.last_error = f"{type(e).__name__}: {e}"[:500]
                continue
            done.add((a.id, page.id))  # 同一次修改同时命中几个触发条件，也只执行一次
            execute(tx, a, page)


def _matches(trigger: dict, kind: str, diff: dict | None) -> bool:
    if trigger.get("type") != kind:
        return False
    if kind == "row_added":
        return True
    pid = trigger.get("prop_id")
    if pid and pid not in diff:
        return False
    if pid and trigger.get("to") not in (None, ""):
        new = diff[pid][1]
        return trigger["to"] in new if isinstance(new, list) else new == trigger["to"]
    return True


def hits(page: Page, conds: list | None, schema: dict, this: str | None = None) -> bool:
    """条目是否满足全部条件。this：触发自动化的那一条，用来找「链接着它的条目」。"""
    for c in conds or []:
        prop = schema.get(c.get("prop"))
        if prop is None or prop.deleted_at:
            return False  # 条件用的列已经没了：宁可不执行，也不要改到不该改的条目
        v, want, op = page.title if prop.type == "title" else (page.props or {}).get(prop.id), c.get("value"), c.get("op")
        if op in ("empty", "filled"):
            ok = (v in (None, "", [], False)) == (op == "empty")
        elif op == "this":
            ok = this is not None and this in (v if isinstance(v, list) else [])
        else:
            if prop.type == "checkbox":
                same = bool(v) == bool(want)
            elif prop.type == "date":
                same = str((v or {}).get("start", ""))[:10] == str((want or {}).get("start", "") if isinstance(want, dict) else want or "")[:10]
            elif isinstance(v, list):
                same = any(x in v for x in (want if isinstance(want, list) else [want]))
            else:
                same = v == want
            ok = same == (op != "not")
        if not ok:
            return False
    return True


class Vars:
    """动作里的变量：{{标题}} 或任意属性名取自触发的条目，{{body.xxx}} 取自 Webhook 收到的 JSON。"""

    def __init__(self, tx, page: Page | None, payload):
        self.tx, self.page, self.payload = tx, page, payload

    def today(self, days: int = 0) -> str:
        """「今天」按自动化创建者所在的时区算，服务器多半跑在 UTC。"""
        s = self.tx.db.scalar(select(User.settings).where(User.id == self.tx.user)) or {}
        t = datetime.now() if s.get("tz_offset") is None else datetime.now(timezone.utc) + timedelta(minutes=tz_of(s))
        return (t + timedelta(days=days)).strftime("%Y-%m-%d")

    def text(self, s) -> str:
        return VAR.sub(lambda m: self._one(m[1].strip()), str(s or ""))

    def _one(self, name: str) -> str:
        if name == "body" or name.startswith("body."):
            v = self.payload
            for k in name.split(".")[1:]:
                v = v.get(k) if isinstance(v, dict) else v[int(k)] if isinstance(v, list) and k.isdigit() and int(k) < len(v) else None
            return "" if v is None else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if self.page is None:
            return ""
        if name.lower() == "title":
            return self.page.title
        prop = next((s for s in self.tx.schema(self.page.db_id).values() if s.name == name and not s.deleted_at), None) if self.page.db_id else None
        if prop is None:
            return ""
        if prop.type == "title":
            return self.page.title
        v, db = (self.page.props or {}).get(prop.id), self.tx.db
        if prop.type == "unique_id":
            return str(self.page.num or "")
        if prop.type in ("created_time", "updated_time"):
            return datetime.fromtimestamp(getattr(self.page, prop.type.replace("time", "at")) / 1000).strftime("%Y-%m-%d %H:%M")
        if prop.type in ("created_by", "updated_by"):
            v, kind = [getattr(self.page, prop.type)], "person"
        else:
            kind = prop.type
        users = dict(db.execute(select(User.id, User.name).where(User.id.in_(v))).all()) if kind == "person" and v else {}
        titles = {i: t for i, t in db.execute(select(Page.id, Page.title).where(Page.id.in_(v))) if self.tx.access.role(i) >= VIEW} if kind in ("relation", "page_ref") and v else {}
        return to_plain(kind, v, prop.config, users, titles)

    def value(self, v, prop: DbProperty, actor: str | None, row: Page | None):
        """动作里写的值 → 真正存进属性的值。"""
        if v == "$now":
            return {"start": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z")}
        if v == "$today":
            return {"start": self.today()}
        if v == "$actor":
            return [actor] if actor else None
        if v == "$this":
            return [self.page.id] if self.page is not None else None
        if isinstance(v, dict) and "$days" in v:  # 触发当天起第几天
            return {"start": self.today(int(v["$days"]))}
        if isinstance(v, dict) and "$add" in v:
            return ((row.props or {}).get(prop.id) or 0 if row is not None else 0) + v["$add"]
        if isinstance(v, dict) and "$text" in v:  # 任何类型都可以用文字加变量来写，再按属性类型识别
            return self._typed(self.text(v["$text"]), prop)
        return self.text(v) if prop.type in ("text", "url", "email", "phone") and isinstance(v, str) else v

    def _typed(self, s: str, prop: DbProperty):
        if prop.type in ("text", "url", "email", "phone"):
            return s
        db, ws, names, titles = self.tx.db, self.tx.ws, {}, {}
        parts = [x.strip() for x in re.split(r"[,，]", s) if x.strip()]
        if prop.type == "person":
            for i, n, e in db.execute(select(User.id, User.name, User.email).join(Member, Member.user_id == User.id).where(Member.workspace_id == ws)):
                names |= {n.strip().lower(): i, e.lower(): i}
        elif prop.type in ("relation", "page_ref"):
            where = [Page.workspace_id == ws, Page.title.in_(parts), Page.trashed_at.is_(None), Page.is_template.is_(False)]
            if prop.type == "relation":
                where.append(Page.db_id == (prop.config or {}).get("database_id"))
            titles = {t.strip().lower(): i for i, t in db.execute(select(Page.id, Page.title).where(*where).limit(200)) if self.tx.access.role(i) >= VIEW}
        pool = OptionPool(prop.config) if prop.type in ("select", "status", "multi_select") else None
        had = len(pool.options) if pool else 0
        v = from_plain(prop.type, s, pool, names, titles)
        if pool and len(pool.options) > had:
            if self.tx.access.role(prop.database_id) < EDIT:
                raise ApiError(403, "forbidden", "new option")
            self.tx.prop_options({"database_id": prop.database_id, "id": prop.id, "upsert": pool.options[had:]})
        return v


def execute(tx, a: Automation, page: Page | None, payload=None) -> None:
    """执行一条自动化。某个动作失败只记录错误，不影响用户本身的修改。"""
    from .ops import Tx

    # 以创建者的身份执行，权限不会超出创建者
    sub = Tx(tx.db, tx.ws, a.created_by, None, automated=True)
    sub._pages, sub._schemas, sub.trusted = tx._pages, tx._schemas, tx.trusted
    a.last_run_at, a.last_error = now(), None
    if a.trigger and sub.access.role(a.database_id) < EDIT:  # 创建者离开了工作区，或不再能改这张表：不再替他往外发东西（按钮没有触发条件，由点的人自己负责）
        a.enabled, a.last_error = False, "creator_no_access"
        return
    var = Vars(sub, page, payload)

    def fill(values: dict | None, db_id: str, row: Page | None) -> tuple[dict, str | None]:
        schema, out, title = sub.schema(db_id), {}, None
        for k, v in (values or {}).items():
            if k in schema and not schema[k].deleted_at:
                if schema[k].type == "title":
                    title = var.text(v["$text"] if isinstance(v, dict) and "$text" in v else v)
                else:
                    out[k] = var.value(v, schema[k], tx.user, row)
        return out, title

    def edit(row: Page, values: dict | None) -> None:
        props, title = fill(values, row.db_id, row)
        sub.page_props({"id": row.id, "set": props})
        if title is not None:
            sub.page_update({"id": row.id, "set": {"title": title}})

    try:
        for act in a.actions or []:
            t = act.get("type")
            if t == "set_props" and page is not None:
                edit(page, act.get("set"))
            elif t == "edit_rows":
                _edit_rows(sub, a, act, page, edit)
            elif t in ("archive", "trash") and page is not None:
                (sub.page_archive if t == "archive" else sub.page_trash)({"id": page.id})
            elif t == "create_row":
                target = act.get("database_id") or a.database_id
                sub.database(target, CONTENT)
                tpl = sub.db.get(Page, act["template_id"]) if act.get("template_id") else None  # 模板删了就建空白的，不让整条自动化停摆
                sub.page_create({"id": new_id(), "db_id": target, "title": var.text(act.get("title")), "template_id": tpl.id if tpl and not tpl.trashed_at and tpl.db_id == target else None, "props": fill(act.get("props"), target, None)[0]})
            elif t == "notify":
                users = set(act.get("user_ids") or [])
                if act.get("prop_id") and page is not None:
                    users |= set((page.props or {}).get(act["prop_id"]) or [])
                for u in users:
                    notify(tx.db, user_id=u, workspace_id=tx.ws, type="automation", page_id=page.id if page else a.database_id, actor_id=None,
                           data={"title": page.title if page else "", "message": var.text(act.get("message")), "name": a.name})
            elif t in ("webhook", "message") and act.get("url"):
                if settings.get(tx.db, "webhook_enabled"):
                    payload = chat_message(act["url"], var.text(act.get("message")) or (page.title if page else a.name)) if t == "message" else {
                        "automation": a.name, "database_id": a.database_id, "page": {"id": page.id, "title": page.title, "props": page.props} if page else None, "at": now()}
                    tx.db.info.setdefault("webhooks", []).append((a.id, act["url"], payload, settings.get(tx.db, "webhook_allow_private")))
    except BROKEN as e:
        a.last_error = f"{type(e).__name__}: {getattr(e, 'code', e)} {getattr(e, 'detail', '')}"[:500]
        log.warning("自动化 %s 执行失败: %s", a.id, a.last_error)
    for k, v in sub.touched.items():
        tx.touched[k] = v
    tx.to_index |= sub.to_index
    tx.unassigned |= sub.unassigned
    tx.views.update(sub.views)
    tx.props.update(sub.props)


def _edit_rows(sub, a: Automation, act: dict, page: Page | None, edit) -> None:
    """批量改某个数据库里满足条件的条目。没有写条件就不动，免得漏配一项把整张表改掉。"""
    target = act.get("database_id") or a.database_id
    schema, conds = sub.schema(target), act.get("where") or []
    if not conds and not act.get("all"):
        return
    sub.database(target, CONTENT)
    rows = list(sub.db.scalars(select(Page).where(Page.db_id == target, Page.trashed_at.is_(None), Page.archived_at.is_(None), Page.is_template.is_(False)).order_by(Page.position)))
    picked = [r for r in rows if hits(r, conds, schema, page.id if page is not None else None)]
    if len(picked) > MAX_EDIT:
        raise ApiError(400, "too_many_rows", f"{len(picked)} > {MAX_EDIT}")
    sub.prefetch(r.id for r in picked)
    for r in picked:
        if sub.access.role(r.id) >= CONTENT:
            edit(sub._pages[r.id], act.get("set"))


def flush_webhooks(db) -> None:
    """事务提交成功后才真正发出 Webhook。"""
    hooks = db.info.pop("webhooks", None)
    if hooks:
        threading.Thread(target=_send_webhooks, args=(hooks,), daemon=True).start()


def chat_message(url: str, text: str) -> dict:
    """各家聊天软件的收信格式不同，按网址认出是哪一家；认不出的按 Slack 格式发，Mattermost、Google Chat 等都收。"""
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith(("discord.com", "discordapp.com")):
        return {"content": text[:2000], "allowed_mentions": {"parse": []}}  # 条目里写了 @everyone 也不会真的群呼
    if host.endswith(("feishu.cn", "larksuite.com")):
        return {"msg_type": "text", "content": {"text": text}}
    if host.endswith(("dingtalk.com", "qyapi.weixin.qq.com")):
        return {"msgtype": "text", "text": {"content": text}}
    if host.endswith("slack.com"):  # Slack 里尖括号有特殊含义：<!channel> 会群呼
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return {"text": text}


def _send_webhooks(hooks) -> None:
    from .db import write_session
    for aid, url, payload, allow_private in hooks:
        why = None
        try:
            _, _, body, status = net.fetch("POST", url, json=payload, allow_private=allow_private, max_bytes=1000)
            if status >= 400:
                why = f"HTTP {status} {body[:200].decode('utf-8', 'replace')}"
        except ApiError as e:
            why = f"{e.code} {e.detail}"
        if why:  # 记到自动化上，界面里看得到。网址里常带密钥，日志只写域名
            log.warning("Webhook 发送失败 %s: %s", urlsplit(url).hostname, why)
            with write_session() as db:
                db.execute(update(Automation).where(Automation.id == aid).values(last_error=f"Webhook: {why}"[:500]))


def check_schedule(t: dict) -> None:
    try:
        ok = t.get("every", "day") in ("day", "week", "month") and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(t.get("at") or "09:00")) and 0 <= int(t.get("weekday") or 0) <= 6 and 1 <= int(t.get("day") or 1) <= 31
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ApiError(400, "invalid_value", "schedule")


def due(trigger: dict, last_run: int | None, tz_offset_min: int) -> bool:
    """定时触发：{type:"schedule", every:"day|week|month", at:"09:00", weekday:0-6, day:1-31}，按创建者时区。"""
    if trigger.get("type") != "schedule":
        return False
    local = datetime.fromtimestamp(now() / 1000 + tz_offset_min * 60, timezone.utc)
    h, _, m = str(trigger.get("at") or "09:00").partition(":")
    slot = local.replace(hour=min(int(h or 9), 23), minute=min(int(m or 0), 59), second=0, microsecond=0)
    if local < slot:
        return False
    if trigger.get("every") == "week" and local.weekday() != int(trigger.get("weekday") or 0):
        return False
    if trigger.get("every") == "month" and local.day != min(int(trigger.get("day") or 1), monthrange(local.year, local.month)[1]):
        return False  # 小月没有 31 号，算在最后一天
    slot_ms = int(slot.timestamp() * 1000) - tz_offset_min * 60_000
    return last_run is None or last_run < slot_ms
