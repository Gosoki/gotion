"""数据库自动化：触发器 + 动作。由自动化产生的修改不会再次触发自动化，杜绝死循环。"""
import logging
import threading
from calendar import monthrange
from datetime import datetime, timezone

from sqlalchemy import select

from . import net, settings
from .errors import ApiError
from .models import Automation, DbProperty, Page
from .notify import notify
from .util import new_id, now

log = logging.getLogger("gotion.automations")


def run_triggers(tx) -> None:
    db_ids = {p.db_id for _, p, _ in tx.triggers if p.db_id}
    if not db_ids:
        return
    autos = list(tx.db.scalars(select(Automation).where(Automation.database_id.in_(db_ids), Automation.enabled.is_(True))))
    if not autos:
        return
    for kind, page, diff in list(tx.triggers):
        for a in autos:
            if a.database_id == page.db_id and _matches(a.trigger, kind, diff):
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


def _value(v, prop: DbProperty, actor: str | None):
    if v == "$now":
        return {"start": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z")}
    if v == "$today":
        return {"start": datetime.now().strftime("%Y-%m-%d")}
    if v == "$actor":
        return [actor] if actor else None
    return v


def execute(tx, a: Automation, page: Page | None) -> None:
    """执行一条自动化。某个动作失败只记录错误，不影响用户本身的修改。"""
    from .ops import Tx

    # 以创建者的身份执行，权限不会超出创建者
    sub = Tx(tx.db, tx.ws, a.created_by, None, automated=True)
    sub._pages, sub._schemas = tx._pages, tx._schemas
    a.last_run_at, a.last_error = now(), None
    try:
        for act in a.actions or []:
            t = act.get("type")
            if t == "set_props" and page is not None:
                schema = sub.schema(page.db_id)
                sub.page_props({"id": page.id, "set": {k: _value(v, schema[k], tx.user) for k, v in (act.get("set") or {}).items() if k in schema}})
            elif t == "create_row":
                target = act.get("database_id") or a.database_id
                schema = sub.schema(target)
                sub.page_create({"id": new_id(), "db_id": target, "title": _tpl(act.get("title"), page), "template_id": act.get("template_id"),
                                 "props": {k: _value(v, schema[k], tx.user) for k, v in (act.get("props") or {}).items() if k in schema}})
            elif t == "notify":
                users = set(act.get("user_ids") or [])
                if act.get("prop_id") and page is not None:
                    users |= set((page.props or {}).get(act["prop_id"]) or [])
                for u in users:
                    notify(tx.db, user_id=u, workspace_id=tx.ws, type="automation", page_id=page.id if page else a.database_id, actor_id=None,
                           data={"title": page.title if page else "", "message": _tpl(act.get("message"), page), "name": a.name})
            elif t == "webhook" and act.get("url"):
                if settings.get(tx.db, "webhook_enabled"):
                    tx.db.info.setdefault("webhooks", []).append((act["url"], {
                        "automation": a.name, "database_id": a.database_id, "page": {"id": page.id, "title": page.title, "props": page.props} if page else None, "at": now()},
                        settings.get(tx.db, "webhook_allow_private")))
    except (ApiError, KeyError, TypeError, ValueError) as e:
        a.last_error = f"{type(e).__name__}: {getattr(e, 'code', e)} {getattr(e, 'detail', '')}"[:500]
        log.warning("自动化 %s 执行失败: %s", a.id, a.last_error)
    for k, v in sub.touched.items():
        tx.touched[k] = v
    tx.to_index |= sub.to_index
    tx.unassigned |= sub.unassigned
    tx.views.update(sub.views)


def _tpl(s: str | None, page: Page | None) -> str:
    return (s or "").replace("{{title}}", page.title if page else "")


def flush_webhooks(db) -> None:
    """事务提交成功后才真正发出 Webhook。"""
    hooks = db.info.pop("webhooks", None)
    if hooks:
        threading.Thread(target=_send_webhooks, args=(hooks,), daemon=True).start()


def _send_webhooks(hooks) -> None:
    for url, payload, allow_private in hooks:
        try:
            net.fetch("POST", url, json=payload, allow_private=allow_private, max_bytes=1000)
        except ApiError as e:
            log.warning("Webhook 发送失败 %s: %s %s", url, e.code, e.detail)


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
