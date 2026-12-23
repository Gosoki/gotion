"""页面：事务提交、详情、正文、分享、历史、反向链接、收藏与浏览记录。"""
import re

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, literal, or_, select

from .. import audit, derive, events, fts, graph, security, serialize, ydoc
from ..db import write_session
from ..deps import ClientId, CurUser, Db, OptUser
from ..derive import backlink_map
from ..errors import ApiError, bad, forbidden, not_found
from ..models import (Activity, DbProperty, DbView, Discussion, Doc, Favorite, GroupMember, Member, Notification, Page, PageLink, PagePermission, PageText, PageVersion, Publish, Reminder, Subscription, TeamspaceMember, User, Visit)
from ..notify import activity, notify
from ..ops import Tx, run_tx
from ..perms import CONTENT, FULL, NONE, ROLE_NAMES, ROLES, VIEW, Access, chunks, descendants_cte
from ..util import fast, new_id, now, phrase, pos_between, valid_id
from ..values import LINK, link_ids
from .comments import open_counts

router = APIRouter(prefix="/api")


class TxBody(BaseModel):
    workspace_id: str
    ops: list[dict] = Field(max_length=5000)


@router.post("/tx")
def tx(body: TxBody, user: CurUser, cid: ClientId):
    with write_session() as db:
        out = run_tx(db, body.workspace_id, user.id, body.ops, cid)
    return fast(out)


def database_bundle(db, a: Access, page_id: str) -> dict:
    """对这个人隐藏的列不给。工作区以外的人还拿不到已删除的列、按钮动作（可能含 Webhook 地址和密钥）。"""
    outsider, hide = a.outsider(page_id), a.hidden(page_id)
    props = [serialize.prop(p) for p in db.scalars(select(DbProperty).where(DbProperty.database_id == page_id).order_by(DbProperty.position, DbProperty.id)) if p.id not in hide and not (outsider and p.deleted_at)]
    if outsider:
        for p in props:
            p["config"] = {k: v for k, v in p["config"].items() if k != "actions"}
    return {"props": props,
            "views": [serialize.view(v) for v in db.scalars(select(DbView).where(DbView.database_id == page_id).order_by(DbView.position, DbView.id))]}


def live_props(rows: list[dict], props: list[dict]) -> None:
    """去掉行里属于已删除列的值。"""
    ok = {p["id"] for p in props}
    for r in rows:
        if r.get("props"):
            r["props"] = {k: v for k, v in r["props"].items() if k in ok}


@router.get("/pages/{pid}")
def page_detail(pid: str, db: Db, user: OptUser):
    a = Access(db, user.id if user else None)
    role = a.require_live(pid)
    chain, cur, seen = [], a.node(pid).parent_id, {pid}
    while cur and cur not in seen:
        seen.add(cur)
        if a.role(cur) >= VIEW:
            chain.append(cur)
        cur = a.node(cur).parent_id if a.node(cur) else None
    # 本页、祖先、所在数据库一次取齐
    got = {q.id: q for q in db.scalars(select(Page).where(Page.id.in_([pid, *chain, *([a.node(pid).db_id] if a.node(pid).db_id else [])])))}
    p, home = got.get(pid), got.get(a.node(pid).db_id or pid)
    if p is None or home is None:  # 刚好在这一瞬间被彻底删除
        raise not_found()
    chain = [{"id": q.id, "title": q.title, "icon": q.icon, "kind": q.kind} for q in (got[i] for i in chain if i in got)]
    out = {"page": a.mask([serialize.page(p)])[0], "role": ROLE_NAMES[role], "ancestors": chain[::-1], "trashed": a.trashed(pid), "member": a.member_role(p.workspace_id) if user else None}
    target = home.id
    if p.kind == "database" or p.db_id:
        b = database_bundle(db, a, target)
        out["database"] = {"page": serialize.page(home), **b} if a.role(target) >= VIEW else {"page": None, "props": b["props"], "views": []}
        out["database"]["role"] = ROLE_NAMES.get(a.role(target))  # 只分享到一行的人，也要知道哪些列改不了
        if out["member"] is None and p.db_id:
            live_props([out["page"]], b["props"])
            out["people"] = serialize.people(db, [out["page"]], out["database"]["props"], [])
    pub = db.get(Publish, pid)
    if pub:
        out["publish"] = {"slug": pub.slug, "indexable": pub.indexable, "allow_duplicate": pub.allow_duplicate, "expires_at": pub.expires_at}
    if user:
        links = select(func.count(PageLink.source_id.distinct())).join(Page, Page.id == PageLink.source_id).where(PageLink.target_id == pid, PageLink.kind != "user", Page.trashed_at.is_(None))
        level = select(Subscription.level).where(Subscription.user_id == user.id, Subscription.page_id == pid)
        out["backlinks"], level = db.execute(select(links.scalar_subquery(), level.scalar_subquery())).one()
        out["open_comments"] = open_counts(db, a, Discussion.page_id == pid).get(pid, 0)
        out["subscription"] = level or "all"
    else:
        out["children"] = [c for c in serialize.pages_where(db, Page.parent_id == pid, Page.db_id.is_(None), Page.trashed_at.is_(None), order=Page.position) if a.role(c["id"]) >= VIEW]
    return fast(out)


@router.get("/docs/{doc_id}")
def doc_state(doc_id: str, db: Db, user: OptUser):
    """正文的 Yjs 全量状态：公开页面与预览用，只给原文，不含未采纳的建议；协作编辑走 WebSocket。"""
    d = db.get(Doc, doc_id) if valid_id(doc_id) else None
    Access(db, user.id if user else None).require_live(d.page_id if d else doc_id)
    return Response(ydoc.original_state(ydoc.load_state(db, doc_id)) or b"", media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


class Ids(BaseModel):
    ids: list[str] = Field(max_length=2000)


@router.post("/pages/lookup")
def lookup(body: Ids, db: Db, user: OptUser):
    """批量取标题与图标（提及、关联、反链用）；无权限的一律不返回。"""
    a = Access(db, user.id if user else None)
    ids = [i for i in body.ids if valid_id(i)]
    a.preload(ids)
    ok = [i for i in ids if (r := a.role(i)) >= CONTENT or r >= VIEW and not (a.outsider(i) and a.trashed(i))]
    out = a.mask([p for part in chunks(ok) for p in serialize.pages_where(db, Page.id.in_(part))])
    for p in out:
        if a.outsider(p["id"]):
            p.pop("props", None)
    return fast(out)


# ── 分享 ─────────────────────────────────────────────────
def grant(db, page_id: str, principal: str, role: str | None, by: str) -> None:
    row = db.get(PagePermission, (page_id, principal))
    if role is None:
        if row:
            db.delete(row)
    elif row:
        row.role = role
    else:
        db.add(PagePermission(page_id=page_id, principal=principal, role=role, created_by=by, created_at=now()))
    db.flush()


def _unseen(db, a: Access, pid: str) -> list[dict]:
    """发布出去的这一页和它的子页面里，用到了哪些访客看不到的表：正文里引用的、合集合并的、仪表盘组件用的。"""
    guest, sub = Access(db, None), descendants_cte([pid])
    inside = select(sub.c.id)
    merges = lambda settings: {x["db"] for x in (settings or {}).get("sources") or () if isinstance(x, dict) and isinstance(x.get("db"), str)}  # noqa: E731
    tiles = lambda cfg: {w["db"] for w in (cfg or {}).get("widgets") or () if isinstance(w, dict) and isinstance(w.get("db"), str)}  # noqa: E731
    here = {i: s for i, s in db.execute(select(Page.id, Page.settings).where(Page.id.in_(inside), Page.kind == "database", Page.trashed_at.is_(None)))}
    # 正文里提到过的表。只是提到名字的不算，下面要看正文确认真的放了进来
    links: dict[str, set[str]] = {}
    for s, target in db.execute(select(PageLink.source_id, PageLink.target_id).join(Page, Page.id == PageLink.target_id).where(PageLink.source_id.in_(inside), PageLink.kind == "page", Page.kind == "database")):
        links.setdefault(target, set()).add(s)
    guest.preload(here.keys() | links.keys())
    dbs = [i for i in here if guest.role(i) >= VIEW]
    used = {x for i in dbs for x in merges(here[i])}
    for part in chunks(dbs):
        for cfg in db.scalars(select(DbView.config).where(DbView.database_id.in_(part), DbView.host_id.is_(None), DbView.type == "dashboard")):
            used |= tiles(cfg)
    more: dict[str, set[str]] = {}  # 放进正文后还会带出别的表：合集的来源、这个块自己的仪表盘
    for part in chunks(links):
        more |= {i: merges(s) for i, s in db.execute(select(Page.id, Page.settings).where(Page.id.in_(part)))}
        for did, host, cfg in db.execute(select(DbView.database_id, DbView.host_id, DbView.config).where(DbView.database_id.in_(part), DbView.host_id.is_not(None), DbView.type == "dashboard")):
            more[host] = more.get(host, set()) | tiles(cfg)
            more[did].add(did)
    docs = {s for target, l in links.items() if guest.role(target) < VIEW or more[target] for s in l}
    guest.preload(docs)
    for s in docs:
        if guest.role(s) < VIEW or guest.trashed(s):
            continue
        for n in ydoc.walk(ydoc.to_json(ydoc.load_state(db, s))):
            if n.get("type") == "database" and (did := n["attrs"].get("databaseId")) in links:
                used |= {did} if guest.role(did) < VIEW else more[did] | more.get(n["attrs"].get("hostId"), set())
    guest.preload(used)
    a.preload(used)
    out = [i for i in used if guest.role(i) < VIEW and a.role(i) >= VIEW and not a.trashed(i)]
    return [{"id": i, "title": t, "full": a.role(i) >= FULL} for i, t in db.execute(select(Page.id, Page.title).where(Page.id.in_(out)).order_by(Page.title, Page.id))]


@router.get("/pages/{pid}/share")
def share_info(pid: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    role = a.require(pid, VIEW)
    p = db.get(Page, pid)
    own = db.execute(select(PagePermission.principal, PagePermission.role).where(PagePermission.page_id == pid)).all()
    inherited, cur, inherit, root = {}, p.parent_id, p.inherit, p
    while inherit and cur:
        q = db.get(Page, cur)
        if q is None:
            break
        for principal, r in db.execute(select(PagePermission.principal, PagePermission.role).where(PagePermission.page_id == cur)):
            if ROLES[r] > ROLES.get(inherited.get(principal, {}).get("role"), 0):
                inherited[principal] = {"role": r, "from": cur}
        root, inherit, cur = q, q.inherit, q.parent_id
    pub = db.get(Publish, pid)
    return {"role": ROLE_NAMES[role], "inherit": p.inherit, "has_parent": bool(p.parent_id or p.teamspace_id), "permissions": [{"principal": x, "role": r} for x, r in own],
            "inherited": [{"principal": k, **v} for k, v in inherited.items()],
            "base": ({"teamspace_id": root.teamspace_id} if root.teamspace_id else {"owner_id": root.owner_id}) if inherit and not cur else None,
            "publish": {"slug": pub.slug, "indexable": pub.indexable, "allow_duplicate": pub.allow_duplicate, "expires_at": pub.expires_at} if pub else None,
            "unseen": _unseen(db, a, pid) if pub else []}


class ShareBody(BaseModel):
    principal: str
    role: str | None = None
    message: str | None = Field(None, max_length=1000)


@router.put("/pages/{pid}/share")
def share_set(pid: str, body: ShareBody, user: CurUser):
    kind, _, ident = body.principal.partition(":")
    if kind not in ("user", "group", "workspace", "public") or (body.role is not None and body.role not in ROLES):
        raise bad("invalid_value")
    if kind == "public" and body.role in ("edit", "full", "content"):
        raise bad("invalid_role", "public can only view or comment")
    with write_session() as db:
        a = Access(db, user.id)
        a.require(pid, FULL)
        p = db.get(Page, pid)
        if kind == "user" and db.get(Member, (p.workspace_id, ident)) is None:
            raise not_found("member")
        had = db.get(PagePermission, (pid, body.principal))
        is_new = body.role and had is None
        if (had.role if had else None) != body.role:
            audit.log_page(db, a, user.id, "page.share", pid, role=body.role, **audit.who(db, body.principal))
        grant(db, pid, body.principal, body.role, user.id)
        _assert_still_full(db, pid, user.id)
        if is_new and kind == "user":
            notify(db, user_id=ident, workspace_id=p.workspace_id, type="share", page_id=pid, actor_id=user.id, data={"title": p.title, "message": body.message or ""})
        if kind == "public" and body.role is None:
            db.execute(delete(Publish).where(Publish.page_id == pid))
        events.emit(db, f"ws:{p.workspace_id}", {"type": "perms"})
    return {"ok": True}


def _managers(db, a: Access, pid: str) -> list[str]:
    """能管理这一页的人，按亲疏排：创建者、所在私人区的主人、直接授权的人、团队空间所有者；都没有才找工作区管理员。"""
    node, root = a.node(pid), a.root(pid)
    chain, cur = [], pid
    while cur and cur not in chain:
        chain.append(cur)
        cur = a.node(cur).parent_id if a.node(cur) else None
    direct = db.scalars(select(PagePermission.principal).where(PagePermission.page_id.in_(chain), PagePermission.role == "full")).all()
    near = [db.get(Page, pid).created_by, root.owner_id, *(x[5:] for x in direct if x.startswith("user:")),
            *db.scalars(select(TeamspaceMember.user_id).where(TeamspaceMember.teamspace_id == root.teamspace_id, TeamspaceMember.role == "owner")),
            *db.scalars(select(GroupMember.user_id).where(GroupMember.group_id.in_([x[6:] for x in direct if x.startswith("group:")])).limit(50))]
    far = db.scalars(select(Member.user_id).where(Member.workspace_id == node.workspace_id, Member.role.in_(("owner", "admin"))).limit(50))

    def able(ids):
        return [u for u in dict.fromkeys(ids) if u and db.get(Member, (node.workspace_id, u)) and Access(db, u).role(pid) >= FULL][:10]
    return able(near) or able(far)


class AskBody(BaseModel):
    message: str = Field("", max_length=1000)


@router.post("/pages/{pid}/request-access")
def request_access(pid: str, body: AskBody, user: CurUser):
    """打不开的页面可以申请访问。不管页面在不在、有没有通知到人，回应都一样，不泄露页面是否存在。"""
    with write_session() as db:
        security.throttle_check(db, f"ask:{user.id}", 20)
        security.throttle_hit(db, f"ask:{user.id}", 3600_000)
        a = Access(db, user.id)
        if a.node(pid) and not a.outsider(pid) and a.role(pid) == NONE and not a.trashed(pid):
            p, day = db.get(Page, pid), now() - 86_400_000
            for uid in _managers(db, a, pid):
                # 同一页一天只提醒同一个人一次
                if not db.scalar(select(Notification.id).where(Notification.user_id == uid, Notification.workspace_id == p.workspace_id, Notification.type == "access",
                                                               Notification.page_id == pid, Notification.actor_id == user.id, Notification.created_at > day).limit(1)):
                    notify(db, user_id=uid, workspace_id=p.workspace_id, type="access", page_id=pid, actor_id=user.id, data={"title": p.title, "text": body.message.strip()})
    return {"ok": True}


def _assert_still_full(db, pid: str, uid: str) -> None:
    db.flush()
    if Access(db, uid).role(pid) < FULL:
        raise bad("would_lose_access")


class InheritBody(BaseModel):
    inherit: bool


@router.put("/pages/{pid}/inherit")
def share_inherit(pid: str, body: InheritBody, user: CurUser):
    """关闭继承：只保留直接授权。先把自己写成完全访问，避免把自己锁在门外。"""
    with write_session() as db:
        a = Access(db, user.id)
        a.require(pid, FULL)
        p = db.get(Page, pid, with_for_update=True)
        if p.inherit != body.inherit:
            audit.log_page(db, a, user.id, "page.inherit", pid, on=body.inherit)
        if not body.inherit:
            grant(db, pid, f"user:{user.id}", "full", user.id)
        p.inherit = body.inherit
        _assert_still_full(db, pid, user.id)
        events.emit(db, f"ws:{p.workspace_id}", {"type": "perms"})
        derive.emit_page(db, p)
    return {"ok": True}


SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


class PublishBody(BaseModel):
    enabled: bool
    slug: str | None = None
    indexable: bool = False
    allow_duplicate: bool = False
    expires_at: int | None = None


@router.put("/pages/{pid}/publish")
def publish(pid: str, body: PublishBody, user: CurUser):
    with write_session() as db:
        a = Access(db, user.id)
        a.require(pid, FULL)
        p, pub = db.get(Page, pid), db.get(Publish, pid)
        if body.enabled != bool(pub):
            audit.log_page(db, a, user.id, "page.publish", pid, on=body.enabled)
        if not body.enabled:
            if pub:
                db.delete(pub)
            grant(db, pid, "public", None, user.id)
        else:
            slug = (body.slug or "").strip().lower() or (pub.slug if pub else pid[-12:])
            if not SLUG.match(slug):
                raise bad("invalid_slug")
            other = db.scalar(select(Publish.page_id).where(Publish.slug == slug))
            if other and other != pid:
                raise ApiError(409, "slug_taken")
            if pub is None:
                pub = Publish(page_id=pid, slug=slug, created_by=user.id, created_at=now())
                db.add(pub)
            pub.slug, pub.indexable, pub.allow_duplicate, pub.expires_at = slug, body.indexable, body.allow_duplicate, body.expires_at
            if db.get(PagePermission, (pid, "public")) is None:
                grant(db, pid, "public", "view", user.id)
        db.flush()
        events.emit(db, f"ws:{p.workspace_id}", {"type": "perms"})
        return {"slug": pub.slug if body.enabled else None}


@router.get("/public/{slug}")
def public_page(slug: str, db: Db):
    pub = db.scalars(select(Publish).where(Publish.slug == slug.lower())).first()
    if pub is None:
        raise not_found()
    a = Access(db, None)
    a.require_live(pub.page_id)
    return {"page_id": pub.page_id, "allow_duplicate": pub.allow_duplicate, "tree": site_tree(db, a, pub.page_id)}


SITE_PAGES = 1000


def site_tree(db, a: Access, root: str) -> list[dict]:
    """网站的目录：根页面和下面的各级子页面，访客看不到的不列。数据库的条目不算，那是表格自己的内容。"""
    live = (Page.trashed_at.is_(None), Page.archived_at.is_(None))
    down = select(Page.id, literal(0).label("depth")).where(Page.id == root).cte("site", recursive=True)
    down = down.union_all(select(Page.id, down.c.depth + 1).join(down, Page.parent_id == down.c.id).where(down.c.depth < 50, Page.db_id.is_(None), *live))
    rows = db.execute(select(Page.id, Page.parent_id, Page.title, Page.icon, Page.kind).join(down, down.c.id == Page.id).order_by(down.c.depth, Page.position).limit(SITE_PAGES)).all()
    a.preload([r.id for r in rows])
    return [{"id": r.id, "parent_id": None if r.id == root else r.parent_id, "title": r.title, "icon": r.icon, "kind": r.kind} for r in rows if a.role(r.id) >= VIEW]


class CopyTo(BaseModel):
    workspace_id: str


@router.post("/pages/{pid}/copy-to")
def copy_to_workspace(pid: str, body: CopyTo, user: CurUser, cid: ClientId):
    """把（公开或有权访问的）页面复制到自己的某个工作区。"""
    with write_session() as db:
        a = Access(db, user.id)
        a.require_live(pid)
        if a.require_member(body.workspace_id) == "guest":
            raise forbidden()
        src = db.get(Page, pid)
        pub = db.get(Publish, pid)
        if a.member_role(src.workspace_id) is None and not (pub and pub.allow_duplicate):
            raise forbidden("duplicate not allowed")
        if src.db_id:
            raise bad("cannot_copy_row")
        if src.workspace_id != body.workspace_id and a.member_role(src.workspace_id):
            a.may_export(src.workspace_id)  # 复制到自己的工作区再导出，等于绕过限制
        t = Tx(db, src.workspace_id, user.id, cid)
        nid = new_id()
        last = db.scalar(select(func.max(Page.position)).where(Page.workspace_id == body.workspace_id, Page.owner_id == user.id))
        t.clone([src], {pid: nid}, dict(parent_id=None, db_id=None, teamspace_id=None, owner_id=user.id), position=pos_between(last, None), target_ws=body.workspace_id)
        t.ws = body.workspace_id
        t.finish()
        return {"id": nid}


class Ids(BaseModel):
    ids: list[str] = Field(max_length=300)


@router.post("/pages/excerpts")
def excerpts(body: Ids, db: Db, user: OptUser):
    """卡片上的正文预览。看不到的页面直接略过。"""
    a = Access(db, user.id if user else None)
    ok = [i for i in dict.fromkeys(body.ids) if a.role(i) >= VIEW and not a.trashed(i)]
    return {i: x.strip() for i, x in db.execute(select(PageText.page_id, func.substr(PageText.text, 1, 600)).where(PageText.page_id.in_(ok)))}


# ── 历史 ─────────────────────────────────────────────────
@router.get("/pages/{pid}/versions")
def versions(pid: str, db: Db, user: CurUser):
    Access(db, user.id).require(pid, CONTENT)
    rows = db.execute(select(PageVersion.id, PageVersion.title, PageVersion.icon, PageVersion.created_by, PageVersion.created_at).where(PageVersion.page_id == pid).order_by(PageVersion.created_at.desc()).limit(500)).all()
    return [dict(zip(("id", "title", "icon", "created_by", "created_at"), r)) for r in rows]


def _version(db, pid: str, vid: str) -> PageVersion:
    v = db.get(PageVersion, vid)
    if v is None or v.page_id != pid:
        raise not_found("version")
    return v


@router.get("/pages/{pid}/versions/{vid}")
def version_state(pid: str, vid: str, db: Db, user: CurUser):
    Access(db, user.id).require(pid, CONTENT)
    return Response(_version(db, pid, vid).state, media_type="application/octet-stream")


@router.post("/pages/{pid}/versions/{vid}/restore")
def version_restore(pid: str, vid: str, user: CurUser):
    """还原 = 追加一次「整体替换」的编辑，正在协作的人会实时看到，历史也不会丢。"""
    with write_session() as db:
        Access(db, user.id).require(pid, CONTENT)
        v, p = _version(db, pid, vid), db.get(Page, pid, with_for_update=True)
        target = ydoc.to_json(v.state)
        ydoc.ensure_doc(db, pid, pid)
        data = ydoc.replace_content(ydoc.load_state(db, pid), target)
        ydoc.append_update(db, pid, data, user.id)
        p.title, p.icon = v.title, v.icon
        events.emit(db, f"doc:{pid}", {"type": "doc", "kind": 2, "doc": pid, "data": data, "origin": None})
        activity(db, p.workspace_id, pid, user.id, "version_restored", {"at": v.created_at}, merge_ms=0)
        derive.derive(db, pid, user.id, force_version=True)
    return {"ok": True}


@router.get("/pages/{pid}/activity")
def page_activity(pid: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    a.require(pid, CONTENT if a.outsider(pid) else VIEW)  # 动态里有属性的新旧值，公开页的外部访客不该看到
    rows = db.scalars(select(Activity).where(Activity.page_id == pid).order_by(Activity.created_at.desc()).limit(200))
    return [x for x in (serialize.activity(r, a.unseen(r.db_id, pid, r.data) if r.type == "props" else set()) for r in rows) if x]


@router.get("/pages/{pid}/viewers")
def page_viewers(pid: str, db: Db, user: CurUser):
    """谁看过这一页。在偏好里关掉浏览记录的人不会出现。"""
    Access(db, user.id).require(pid, CONTENT)
    rows = db.execute(select(Visit, User.settings).join(User, User.id == Visit.user_id).where(Visit.page_id == pid).order_by(Visit.visited_at.desc()).limit(500))
    return [{"user_id": v.user_id, "visited_at": v.visited_at, "count": v.count} for v, s in rows if v.user_id == user.id or not (s or {}).get("hide_visits")]


MENTIONS = 50  # 一次最多列出多少处


@router.get("/pages/{pid}/backlinks")
def backlinks(pid: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    a.require(pid, VIEW)
    kinds: dict[str, set[str]] = {}
    for i, k in db.execute(select(PageLink.source_id, PageLink.kind).where(PageLink.target_id == pid, PageLink.kind != "user").limit(1000)):
        kinds.setdefault(i, set()).add(k)
    a.preload(list(kinds))
    ids = [i for i in kinds if a.role(i) >= VIEW and not a.trashed(i)]
    pages = a.mask(serialize.pages_where(db, Page.id.in_(ids), order=Page.updated_at.desc())) if ids else []
    schemas: dict[str, dict] = {}
    for s in db.scalars(select(DbProperty).where(DbProperty.database_id.in_({p["db_id"] for p in pages if p.get("db_id")}), DbProperty.deleted_at.is_(None)).order_by(DbProperty.position, DbProperty.id)):
        schemas.setdefault(s.database_id, {})[s.id] = s
    out, title = [], db.scalar(select(Page.title).where(Page.id == pid)) or ""
    quote = lambda x, y: ["…" * (len(x) > 40) + x[-40:], title, y[:80] + "…" * (len(y) > 80)] if (x + y).strip() else None  # noqa: E731
    first = [p["id"] for p in pages if "page" in kinds[p["id"]]][:MENTIONS]  # 要解开正文才知道写在哪句话里，只看最近改过的这些
    docs: dict[str, list[str]] = {}
    for d, i in db.execute(select(Doc.id, Doc.page_id).where(Doc.page_id.in_(first)).order_by(Doc.id != Doc.page_id)):
        docs.setdefault(i, []).append(d)
    for p in pages:
        sc, props = schemas.get(p.get("db_id"), {}), p.get("props") or {}  # 按列的顺序找：PostgreSQL 存的 JSON 不保留键的先后
        via = [s.name for k, s in sc.items() if k in props and pid in link_ids({k: props[k]}, sc)]
        if via or "page" in kinds[p["id"]]:  # 只剩已删除的属性在引用，就不算
            cell = next((props[k] for k, s in sc.items() if s.type == "text" and f"[[{pid}" in str(props.get(k))), None)
            text = quote(*(LINK.sub(" ", x) for x in cell.split(f"[[{pid}]]", 1))) if cell and f"[[{pid}]]" in cell else None
            for d in docs.get(p["id"], ()) if not text else ():
                if (s := ydoc.load_state(db, d)) and pid.encode() in s and (hit := ydoc.around(ydoc.to_json(s), pid)):
                    text = quote(*hit)
                    break
            out.append({"page": p, "via": via, **({"text": text} if text else {})})
    return fast(out)


@router.get("/pages/{pid}/mentions")
def mentions(pid: str, db: Db, user: CurUser):
    """文字里写到了这一页的名字、却没有链接过来的地方。已经链接过来的页面不再列出。"""
    a = Access(db, user.id)
    a.require(pid, VIEW)
    ws, title = db.execute(select(Page.workspace_id, Page.title).where(Page.id == pid)).one()
    find = phrase(title or "")
    if find is None:
        return []
    linked = set(db.scalars(select(PageLink.source_id).where(PageLink.target_id == pid, PageLink.kind != "user")))
    ids = [i for i, _ in fts.search(db, ws, title, 400) if i != pid and i not in linked]
    a.preload(ids)
    ids = [i for i in ids if a.role(i) >= VIEW and not a.trashed(i) and not a.archived(i)]
    out: list[dict] = []
    for part in chunks(ids, 100):
        pages = {p["id"]: p for p in a.mask(serialize.pages_where(db, Page.id.in_(part), Page.is_template.is_(False)))}
        texts = dict(db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_(part))).all())
        cols: dict[str, list] = {}
        for s in db.scalars(select(DbProperty).where(DbProperty.database_id.in_({p["db_id"] for p in pages.values() if p.get("db_id")}), DbProperty.type == "text", DbProperty.deleted_at.is_(None)).order_by(DbProperty.position)):
            cols.setdefault(s.database_id, []).append(s)
        for p in (pages[i] for i in part if i in pages):
            can, props = a.role(p["id"]) >= CONTENT, p.get("props") or {}
            hit = next(((s, v) for s in cols.get(p.get("db_id"), []) if isinstance(v := props.get(s.id), str) and find.search(LINK.sub(" ", v))), None)
            if hit:
                s, raw = hit
                text = LINK.sub(" ", raw)
                can = can and s.id not in a.limits(p["db_id"])
            else:
                s, text = None, texts.get(p["id"], "")
            m = find.search(text)
            if m:
                at = max(0, m.start() - 30)
                out.append({"page": p, "prop": s and {"id": s.id, "name": s.name, "linked": find.sub(f"[[{pid}]]", raw, count=1)}, "can": can,
                            "text": ["…" * (at > 0) + text[at:m.start()], m.group(), text[m.end():m.end() + 60] + "…" * (len(text) > m.end() + 60)]})
                if len(out) == MENTIONS:
                    return fast(out)
    return fast(out)


class LinkMention(BaseModel):
    target: str


@router.post("/pages/{pid}/link-mention")
def link_mention(pid: str, body: LinkMention, user: CurUser):
    """把这一页正文里第一处写到 target 名字的文字换成链接，正在协作的人会实时看到。"""
    with write_session() as db:
        a = Access(db, user.id)
        a.require_live(pid, CONTENT)
        a.require(body.target, VIEW)
        db.get(Page, pid, with_for_update=True)
        find = phrase(db.scalar(select(Page.title).where(Page.id == body.target)) or "")
        for did in db.scalars(select(Doc.id).where(Doc.page_id == pid).order_by(Doc.id != pid)) if find else ():
            data = ydoc.link_phrase(ydoc.load_state(db, did), find, body.target)
            if data:
                ydoc.append_update(db, did, data, user.id)
                events.emit(db, f"doc:{did}", {"type": "doc", "kind": 2, "doc": did, "data": data, "origin": None})
                derive.derive(db, did, user.id)
                return {"ok": True}
    raise ApiError(409, "mention_gone")


@router.get("/databases/{did}/backlinks")
def database_backlinks(did: str, db: Db, user: CurUser):
    """供「反向链接」列使用。"""
    a = Access(db, user.id)
    a.require(did, VIEW)
    return fast(backlink_map(db, a, did))


@router.get("/workspaces/{ws_id}/graph")
def link_graph(ws_id: str, db: Db, user: CurUser, root: str | None = None, depth: int = 2):
    """关系图。root 为空时看整个工作区；给了页面就从它往外找 depth 圈，给了数据库就从它的每一行往外找。"""
    a = Access(db, user.id)
    a.require_member(ws_id)
    if root:
        a.require_live(root, VIEW)
        if a.node(root).workspace_id != ws_id:
            raise not_found()
    return fast(graph.build(db, a, ws_id, root, max(1, min(depth, 4))))


# ── 个人状态 ─────────────────────────────────────────────
class FavBody(BaseModel):
    on: bool
    position: str | None = None


@router.put("/pages/{pid}/favorite")
def favorite(pid: str, body: FavBody, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require(pid, VIEW)
        f = db.get(Favorite, (user.id, pid))
        if not body.on:
            if f:
                db.delete(f)
            return {"ok": True}
        pos = body.position or pos_between(db.scalar(select(func.max(Favorite.position)).where(Favorite.user_id == user.id)), None)
        if f:
            f.position = pos[:200]
        else:
            db.add(Favorite(user_id=user.id, page_id=pid, position=pos[:200]))
        return {"ok": True, "position": pos}


@router.put("/pages/{pid}/visit")
def visit(pid: str, user: CurUser):
    with write_session() as db:
        if Access(db, user.id).role(pid) == NONE:
            return {"ok": False}
        v = db.get(Visit, (user.id, pid))
        if v:
            v.visited_at, v.count = now(), v.count + 1
        else:
            db.add(Visit(user_id=user.id, page_id=pid, visited_at=now(), count=1))
    return {"ok": True}


class SubBody(BaseModel):
    level: str


@router.put("/pages/{pid}/subscription")
def subscription(pid: str, body: SubBody, user: CurUser):
    if body.level not in ("all", "mentions", "off"):
        raise bad("invalid_value")
    with write_session() as db:
        Access(db, user.id).require(pid, VIEW)
        s = db.get(Subscription, (user.id, pid))
        if s:
            s.level = body.level
        else:
            db.add(Subscription(user_id=user.id, page_id=pid, level=body.level))
    return {"ok": True}


# ── 回收站 ───────────────────────────────────────────────
@router.get("/workspaces/{ws_id}/trash")
def trash(ws_id: str, db: Db, user: CurUser, q: str = ""):
    a = Access(db, user.id)
    a.require_member(ws_id)
    where = [Page.workspace_id == ws_id, Page.trashed_at.is_not(None)]
    if q.strip():
        where.append(func.lower(Page.title).contains(q.strip().lower(), autoescape=True))
    rows = serialize.pages_where(db, *where, order=Page.trashed_at.desc(), limit=500)
    a.preload([r["id"] for r in rows])
    return a.mask([r for r in rows if a.role(r["id"]) >= CONTENT])


@router.get("/workspaces/{ws_id}/archive")
def archive(ws_id: str, db: Db, user: CurUser, q: str = ""):
    a = Access(db, user.id)
    a.require_member(ws_id)
    where = [Page.workspace_id == ws_id, Page.archived_at.is_not(None), Page.trashed_at.is_(None)]
    if q.strip():
        where.append(func.lower(Page.title).contains(q.strip().lower(), autoescape=True))
    rows = serialize.pages_where(db, *where, order=Page.archived_at.desc(), limit=500)
    a.preload([r["id"] for r in rows])
    return a.mask([r for r in rows if a.role(r["id"]) >= VIEW and not a.trashed(r["id"])])


# ── 首页 ─────────────────────────────────────────────────
@router.get("/workspaces/{ws_id}/home")
def home(ws_id: str, db: Db, user: CurUser):
    """我的任务（分配给我的行）与即将到来的提醒。"""
    a = Access(db, user.id)
    a.require_member(ws_id)
    person = {}
    for p in db.scalars(select(DbProperty).join(Page, Page.id == DbProperty.database_id).where(Page.workspace_id == ws_id, Page.trashed_at.is_(None), DbProperty.type == "person", DbProperty.deleted_at.is_(None))):
        person.setdefault(p.database_id, []).append(p.id)
    a.preload(person)
    dbs = [d for d in person if a.role(d) >= VIEW and not a.trashed(d) and not a.archived(d)]
    person = {d: [k for k in person[d] if k not in a.hidden(d)] for d in dbs}
    from sqlalchemy import String, cast
    tasks = []
    for part in chunks(dbs, 100):
        rows = serialize.pages_where(db, Page.db_id.in_(part), Page.trashed_at.is_(None), Page.archived_at.is_(None), Page.is_template.is_(False), cast(Page.props, String).contains(user.id), order=Page.updated_at.desc(), limit=300)
        tasks += [r for r in rows if any(user.id in (r.get("props", {}).get(k) or []) for k in person[r["db_id"]])]
    a.preload([r["id"] for r in tasks if r.get("inherit") is False or a.guarded(r["db_id"])])
    tasks = [r for r in tasks if a.role(r["id"]) >= VIEW]
    a.mask(tasks)
    bundles = {d: database_bundle(db, a, d)["props"] for d in {t["db_id"] for t in tasks}}
    reminders = db.execute(select(Reminder.page_id, Reminder.remind_at, Page.title, Page.icon, Page.db_id, Reminder.source).join(Page, Page.id == Reminder.page_id)
                           .where(Reminder.user_id == user.id, Reminder.sent_at.is_(None), Page.workspace_id == ws_id, Page.trashed_at.is_(None)).order_by(Reminder.remind_at).limit(20)).all()
    a.preload([r.page_id for r in reminders])
    reminders = [r[:4] for r in reminders if a.role(r.page_id) >= VIEW and derive.reminds(a, r.db_id, r.source)]
    names = dict(db.execute(select(Page.id, Page.title).where(Page.id.in_(bundles))).all()) if bundles else {}
    return {"tasks": tasks[:100], "props": bundles, "databases": names, "reminders": [dict(zip(("page_id", "remind_at", "title", "icon"), r)) for r in reminders]}


@router.get("/users/lookup")
def users_lookup(ids: str, db: Db, user: CurUser):
    """已离开工作区的历史作者也要能显示名字。仅限与自己有共同工作区或共同页面痕迹的 id。"""
    want = [i for i in ids.split(",") if valid_id(i)][:200]
    mine = select(Member.workspace_id).where(Member.user_id == user.id)
    seen = set(db.scalars(select(Member.user_id).where(Member.workspace_id.in_(mine), Member.user_id.in_(want))))
    seen |= set(db.scalars(select(Page.created_by).where(Page.workspace_id.in_(mine), Page.created_by.in_(want)).distinct()))
    return [{"id": i, "name": n, "avatar": av} for i, n, av in db.execute(select(User.id, User.name, User.avatar).where(User.id.in_(seen)))]
