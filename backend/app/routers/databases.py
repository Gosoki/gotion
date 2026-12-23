"""数据库：分批取行、表格导入、自动化、公开表单。"""
import hmac
import json
import secrets

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select

from .. import security, serialize, settings, tabular
from ..db import write_session
from ..deps import ClientId, CurUser, Db, OptUser
from ..errors import ApiError, bad, not_found
from ..models import Activity, Automation, DbProperty, DbView, Member, Page
from ..ops import Tx
from ..perms import CONTENT, EDIT, ROLE_NAMES, VIEW, Access
from ..util import fast, new_id, now, tz_of
from ..wikilinks import Linker
from .pages import database_bundle, live_props

router = APIRouter(prefix="/api")
PAGE = 2000
HOOK_BYTES = 262_144


@router.get("/databases/{did}")
def database(did: str, db: Db, user: OptUser):
    a = Access(db, user.id if user else None)
    a.require_live(did)
    p = db.get(Page, did)
    if p.kind != "database":
        raise bad("not_a_database")
    b = database_bundle(db, a, did)
    return fast({"page": serialize.page(p), **b, **_rows(db, a, did, None, b)})


@router.get("/databases/{did}/rows")
def rows(did: str, db: Db, user: OptUser, after: str | None = None):
    a = Access(db, user.id if user else None)
    a.require_live(did)
    return fast(_rows(db, a, did, after, None))


def _rows(db, a: Access, did: str, after: str | None, bundle: dict | None = None) -> dict:
    where = [Page.db_id == did, Page.trashed_at.is_(None)]
    if after:
        pos, _, pid = after.partition("~")
        where.append(or_(Page.position > pos, and_(Page.position == pos, Page.id > pid)))
    out = a.mask(serialize.pages_where(db, *where, order=(Page.position, Page.id), limit=PAGE))
    cursor = f"{out[-1]['position']}~{out[-1]['id']}" if len(out) == PAGE else None
    # 绝大多数行直接继承数据库权限；只有关闭了继承的行、设了条目规则的表需要逐条判断
    guard = a.guarded(did) and a.role(did) < EDIT
    restricted = [r["id"] for r in out if guard or r.get("inherit") is False]
    if restricted:
        a.preload(restricted)
        hidden = {i for i in restricted if a.role(i) < VIEW}
        out = [r for r in out if r["id"] not in hidden]
    res = {"rows": out, "cursor": cursor}
    if guard:
        res["roles"] = {r["id"]: ROLE_NAMES[a.role(r["id"])] for r in out}
    if a.outsider(did):
        b = bundle or database_bundle(db, a, did)
        live_props(out, b["props"])
        res["people"] = serialize.people(db, out, b["props"], b["views"])
    return res


@router.get("/databases/{did}/activity")
def database_activity(did: str, db: Db, user: CurUser, before: str = "", by: str = Query("", alias="user"), size: int = Query(100, ge=1, le=200)):
    """整张表的改动记录，新的在前。看不到的条目和列不列出来，所以一页可能不满；next 为空才是到头。"""
    a = Access(db, user.id)
    a.require_live(did, CONTENT)
    where = [Activity.db_id == did]
    if by:
        where.append(Activity.user_id == by)
    if before:
        ts, _, aid = before.partition("~")
        if not ts.isdigit():
            raise bad("bad_cursor")
        where.append(or_(Activity.created_at < int(ts), and_(Activity.created_at == int(ts), Activity.id < aid)))
    acts = list(db.scalars(select(Activity).where(*where).order_by(Activity.created_at.desc(), Activity.id.desc()).limit(size)))
    ids = {x.page_id for x in acts}
    a.preload(ids)
    pages = {p.id: p for p in db.execute(select(Page.id, Page.title, Page.icon, Page.trashed_at).where(Page.id.in_(ids)))}
    hide, out = a.hidden(did), []
    for x in acts:
        p, item = pages.get(x.page_id), serialize.activity(x, hide)
        if p and item and a.role(p.id) >= (CONTENT if p.trashed_at else VIEW):
            out.append({**item, "page_id": p.id, "title": p.title, "icon": p.icon, "trashed": p.trashed_at is not None})
    return {"items": out, "next": f"{acts[-1].created_at}~{acts[-1].id}" if len(acts) == size else None}


# ── 导入 CSV / Excel ─────────────────────────────────────
@router.post("/databases/{did}/import")
async def import_rows(did: str, user: CurUser, cid: ClientId, file: UploadFile = File(...), has_header: bool = Form(True)):
    data = await file.read()
    from starlette.concurrency import run_in_threadpool

    def work():
        headers, body = tabular.parse(file.filename or "", data, has_header)
        with write_session() as db:
            a = Access(db, user.id)
            a.require(did, CONTENT)
            ws = a.node(did).workspace_id
            t = Tx(db, ws, user.id, cid)
            res = tabular.import_rows(t, did, headers, body, links=Linker(db, t.access, ws), tz=tz_of(user.settings))
            t.finish()
            return res
    return await run_in_threadpool(work)


# ── 自动化 ───────────────────────────────────────────────
class AutomationBody(BaseModel):
    name: str = Field("", max_length=200)
    trigger: dict
    actions: list[dict] = Field(max_length=20)
    enabled: bool = True


def _auto(x: Automation) -> dict:
    return {"id": x.id, "database_id": x.database_id, "name": x.name, "trigger": x.trigger, "actions": x.actions, "enabled": x.enabled, "last_run_at": x.last_run_at, "last_error": x.last_error, "created_by": x.created_by}


def _check(body: AutomationBody, old: dict | None = None):
    t, more = body.trigger, body.trigger.get("or") or []
    if t.get("type") not in ("row_added", "prop_changed", "schedule", "webhook") or len(more) > 10 or any(x.get("type") not in ("row_added", "prop_changed") for x in more):
        raise bad("invalid_value", "trigger")
    if any(x.get("type") not in ("set_props", "edit_rows", "create_row", "archive", "trash", "notify", "webhook", "message") for x in body.actions):
        raise bad("invalid_value", "action")
    if t["type"] == "schedule":
        from ..automations import check_schedule
        check_schedule(t)
    for l in [t.get("where"), *(x.get("where") for x in body.actions)]:
        if l is not None and (not isinstance(l, list) or any(not isinstance(c, dict) for c in l)):
            raise bad("invalid_value", "where")
    if t["type"] == "webhook":  # 网址里的密钥由服务端生成，改别的设置时保持不变
        t["secret"] = (old or {}).get("secret") or secrets.token_urlsafe(24)


@router.get("/databases/{did}/automations")
def automations(did: str, db: Db, user: CurUser):
    Access(db, user.id).require(did, EDIT)
    return [_auto(x) for x in db.scalars(select(Automation).where(Automation.database_id == did).order_by(Automation.created_at))]


@router.post("/databases/{did}/automations")
def automation_create(did: str, body: AutomationBody, user: CurUser):
    _check(body)
    with write_session() as db:
        Access(db, user.id).require(did, EDIT)
        x = Automation(id=new_id(), database_id=did, name=body.name, trigger=body.trigger, actions=body.actions, enabled=body.enabled, created_by=user.id, created_at=now(),
                       last_run_at=now() if body.trigger["type"] == "schedule" else None)
        db.add(x)
        db.flush()
        return _auto(x)


def _find(db, aid: str, user) -> Automation:
    x = db.get(Automation, aid)
    if x is None:
        raise not_found("automation")
    Access(db, user.id).require(x.database_id, EDIT)
    return x


@router.put("/automations/{aid}")
def automation_update(aid: str, body: AutomationBody, user: CurUser):
    with write_session() as db:
        x = _find(db, aid, user)
        _check(body, x.trigger)
        if body.trigger["type"] == "schedule" and (x.trigger != body.trigger or not x.enabled):
            x.last_run_at = now()  # 改了时间或重新启用：从下一个时间点算起，不把今天已过的补跑一次
        # 动作以创建者身份执行，因此改动者必须接管归属，防止借用他人权限
        x.name, x.trigger, x.actions, x.enabled, x.created_by, x.last_error = body.name, body.trigger, body.actions, body.enabled, user.id, None
        return _auto(x)


@router.delete("/automations/{aid}")
def automation_delete(aid: str, user: CurUser):
    with write_session() as db:
        db.delete(_find(db, aid, user))
    return {"ok": True}


@router.post("/hooks/{aid}/{secret}")
async def hook(aid: str, secret: str, request: Request):
    """入站 Webhook：外部系统把 JSON 发到这个网址，就触发对应的自动化。网址本身就是凭据，不需要登录。"""
    from starlette.concurrency import run_in_threadpool
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > HOOK_BYTES:
            raise ApiError(413, "too_large")
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise bad("invalid_json") from None

    def work():
        from ..automations import execute
        with write_session() as db:
            x = db.get(Automation, aid)
            if x is None or not x.enabled or x.trigger.get("type") != "webhook" or not hmac.compare_digest(str(x.trigger.get("secret")).encode(), secret.encode()):
                raise not_found("hook")
            limit = settings.get(db, "hook_hourly_max")
            if not limit:
                raise ApiError(403, "disabled")
            security.throttle_check(db, f"hook:{aid}", limit)
            security.throttle_hit(db, f"hook:{aid}", 3600_000)
            host = db.get(Page, x.database_id)
            if host is None or host.trashed_at:
                raise not_found("hook")
            t = Tx(db, host.workspace_id, x.created_by, automated=True)
            execute(t, x, None, payload)
            t.finish()
            return {"ok": x.last_error is None, **({"error": x.last_error} if x.last_error else {})}
    return await run_in_threadpool(work)


class ButtonBody(BaseModel):
    page_id: str
    prop_id: str


@router.post("/buttons/run")
def run_button(body: ButtonBody, user: CurUser, cid: ClientId):
    """按钮属性：对当前行执行预设动作，以点击者自己的权限运行。"""
    from ..automations import execute
    with write_session() as db:
        a = Access(db, user.id)
        a.require(body.page_id, CONTENT)
        t = Tx(db, a.node(body.page_id).workspace_id, user.id, cid)
        page = t.page(body.page_id, CONTENT)
        prop = db.get(DbProperty, (page.db_id, body.prop_id)) if page.db_id else None
        limit = a.limits(page.db_id).get(body.prop_id) if page.db_id else None
        if prop is None or prop.type != "button" or limit == "hidden":
            raise not_found("button")
        if limit:
            raise ApiError(403, "locked_property", prop.name)
        x = Automation(id=new_id(), database_id=page.db_id, name=prop.name, trigger={}, actions=(prop.config or {}).get("actions", []), created_by=user.id, created_at=now())
        t.trusted = page.db_id
        execute(t, x, page)
        out = t.finish()
        if x.last_error:
            out["error"] = x.last_error
        return out


# ── 表单 ─────────────────────────────────────────────────
def _blank(v) -> bool:
    return v is None or v is False or v == "" or v == []  # 数字 0 是有效回答


FORM_TYPES = {"title", "text", "number", "select", "multi_select", "status", "date", "checkbox", "url", "email", "phone"}


def _form(db, vid: str, user) -> tuple[DbView, Page]:
    v = db.get(DbView, vid)
    if v is None or v.type != "form" or not (v.config or {}).get("public"):
        raise not_found("form")
    p = db.get(Page, v.database_id)
    if p is None or Access(db, None).trashed(p.id):
        raise not_found("form")
    if v.config.get("members_only"):
        if user is None:
            raise ApiError(401, "login_required")
        if db.get(Member, (p.workspace_id, user.id)) is None:
            raise not_found("form")
    return v, p


def _questions(db, v: DbView) -> list[tuple[dict, DbProperty]]:
    schema = {p.id: p for p in db.scalars(select(DbProperty).where(DbProperty.database_id == v.database_id, DbProperty.deleted_at.is_(None)))}
    for k in Access(db, v.created_by).limits(v.database_id):  # 提交是以表单创建者的身份写入的
        schema.pop(k, None)
    qs = (v.config or {}).get("questions") or [{"id": p.id} for p in sorted(schema.values(), key=lambda p: p.position) if not (p.config or {}).get("restrict")]  # 限制过的列要明确选进来才出现
    return [(x, schema[x["id"]]) for x in qs if x.get("id") in schema and schema[x["id"]].type in FORM_TYPES and not x.get("hidden")]


def _visible(qs: list[tuple[dict, DbProperty]], vals: dict) -> list[tuple[dict, DbProperty]]:
    """按条件显示后真正要回答的题目。规则与前端 questions.ts 保持一致。"""
    ids, hidden, out = {s.id for _, s in qs}, set(), []
    for x, s in qs:
        w = x.get("when") or {}
        if w.get("id") in ids:
            v = vals.get(w["id"])
            hit = any(i in w["any"] for i in (v if isinstance(v, list) else [v])) if w.get("any") else not _blank(v)
            if not hit or w["id"] in hidden:
                hidden.add(s.id)
                continue
        out.append((x, s))
    return out


@router.get("/forms/{vid}")
def form_get(vid: str, db: Db, user: OptUser):
    v, p = _form(db, vid, user)
    c = v.config or {}
    return {"id": v.id, "title": c.get("title") or v.name or p.title, "description": c.get("description") or "", "icon": p.icon, "cover": p.cover, "submit_label": c.get("submit_label"), "submit_color": c.get("submit_color"), "done_message": c.get("done_message"), "record_user": bool(c.get("record_user")),
            "questions": [{"id": s.id, "type": s.type, "name": x.get("label") or s.name, "description": x.get("description") or s.description or "", "required": bool(x.get("required")), "long": bool(x.get("long")), "when": x.get("when"),
                           "options": (s.config or {}).get("options", [])} for x, s in _questions(db, v)]}


class FormSubmit(BaseModel):
    values: dict


@router.post("/forms/{vid}")
def form_submit(vid: str, body: FormSubmit, request: Request, user: OptUser):
    with write_session() as db:
        v, p = _form(db, vid, user)
        key = f"form:{security.client_ip(request)}"
        security.throttle_check(db, key, 60)
        security.throttle_hit(db, key, 3600_000)
        title, props = "", {}
        for x, s in _visible(_questions(db, v), body.values):
            val = body.values.get(s.id)
            if x.get("required") and _blank(val):
                raise bad("field_required", s.id)
            if _blank(val):
                continue
            if s.type == "title":
                title = str(val)
                continue
            if s.type in ("select", "status", "multi_select"):
                valid = {o["id"] for o in (s.config or {}).get("options", [])}
                if not set(val if isinstance(val, list) else [val]) <= valid:
                    raise bad("invalid_value", s.id)
            props[s.id] = val
        # 以视图创建者的身份写入；提交者本身不需要任何权限
        t = Tx(db, p.workspace_id, v.created_by)
        row = t.page_create({"id": new_id(), "db_id": p.id, "title": title, "props": props})
        if user and v.config.get("record_user") and db.get(Member, (p.workspace_id, user.id)):
            row.created_by = row.updated_by = user.id
        t.finish()
    return {"ok": True}
