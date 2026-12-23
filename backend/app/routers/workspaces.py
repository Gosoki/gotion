"""工作区、成员、邀请、用户组、团队空间。"""
import re
import secrets

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from .. import audit, events, serialize, settings
from ..db import write_session
from ..deps import CurUser, Db
from ..errors import ApiError, bad, forbidden, not_found
from ..files import url_of
from ..models import (Automation, CustomEmoji, Favorite, File, Group, GroupMember, Invite, Member, Page, PagePermission, Teamspace, TeamspaceMember, User, Visit, Workspace)
from ..notify import unread_count
from ..perms import NONE, ROLE_NAMES, ROLES, Access, chunks
from ..util import fast, new_id, now, pos_between

router = APIRouter(prefix="/api")
WS_ROLES = ("owner", "admin", "member", "guest")
GENERAL = {"zh": "公共空间", "ja": "共有スペース", "en": "General"}


def create_workspace(db, user: User, name: str, locale: str = "zh") -> Workspace:
    w = Workspace(id=new_id(), name=name[:100], icon=None, settings={}, created_by=user.id, created_at=now())
    db.add(w)
    db.flush()
    db.add(Member(workspace_id=w.id, user_id=user.id, role="owner", created_at=now()))
    t = Teamspace(id=new_id(), workspace_id=w.id, name=GENERAL.get(locale, GENERAL["en"]), icon="🏠", access="open", default_role="full", auto_join=True, position="V", created_by=user.id, created_at=now())
    db.add(t)
    db.flush()
    db.add(TeamspaceMember(teamspace_id=t.id, user_id=user.id, role="owner"))
    db.flush()
    return w


def join_defaults(db, ws_id: str, user_id: str) -> None:
    """把正式成员放进设为「自动加入」的团队空间。"""
    for tid in db.scalars(select(Teamspace.id).where(Teamspace.workspace_id == ws_id, Teamspace.auto_join)).all():
        if db.get(TeamspaceMember, (tid, user_id)) is None:
            db.add(TeamspaceMember(teamspace_id=tid, user_id=user_id, role="member"))


def member_list(db, ws_id: str, emails: bool = True) -> list[dict]:
    rows = db.execute(select(User.id, User.name, User.email, User.avatar, Member.role, Member.created_at).join(Member, Member.user_id == User.id).where(Member.workspace_id == ws_id).order_by(Member.created_at)).all()
    return [{"id": i, "name": n, "email": e if emails else "", "avatar": a, "role": r, "joined_at": t} for i, n, e, a, r, t in rows]


def group_list(db, ws_id: str) -> list[dict]:
    gs = list(db.scalars(select(Group).where(Group.workspace_id == ws_id).order_by(Group.name)))
    ms = db.execute(select(GroupMember.group_id, GroupMember.user_id).where(GroupMember.group_id.in_([g.id for g in gs]))).all()
    return [{"id": g.id, "name": g.name, "icon": g.icon, "members": [u for gid, u in ms if gid == g.id]} for g in gs]


def teamspace_list(db, ws_id: str, access: Access) -> list[dict]:
    ts = list(db.scalars(select(Teamspace).where(Teamspace.workspace_id == ws_id).order_by(Teamspace.position, Teamspace.id)))
    ms = db.execute(select(TeamspaceMember.teamspace_id, TeamspaceMember.user_id, TeamspaceMember.role).where(TeamspaceMember.teamspace_id.in_([t.id for t in ts]))).all()
    guest = access.member_role(ws_id) == "guest"
    out = []
    for t in ts:
        mine = next((r for tid, u, r in ms if tid == t.id and u == access.user_id), None)
        if (t.access == "private" or guest) and not mine:
            continue
        out.append({"id": t.id, "name": t.name, "icon": t.icon, "description": t.description, "access": t.access, "default_role": t.default_role, "auto_join": t.auto_join, "position": t.position,
                    "joined": bool(mine), "my_role": ROLE_NAMES.get(access.teamspace_role(t.id)), "members": [{"id": u, "role": r} for tid, u, r in ms if tid == t.id]})
    return out


def emoji_list(db, ws_id: str) -> list[dict]:
    return [{"id": e.id, "name": e.name, "url": e.url, "created_by": e.created_by} for e in db.scalars(select(CustomEmoji).where(CustomEmoji.workspace_id == ws_id, CustomEmoji.removed_at.is_(None)).order_by(CustomEmoji.name))]


@router.get("/workspaces/{ws_id}/boot")
def workspace_boot(ws_id: str, db: Db, user: CurUser):
    a = Access(db, user.id)
    role = a.require_member(ws_id)
    w = db.get(Workspace, ws_id)
    ids = {i for i in a.preload_tree(ws_id) if a.role(i) > NONE and not a.trashed(i)}
    pages = [p for p in serialize.pages_where(db, Page.workspace_id == ws_id, Page.db_id.is_(None), Page.trashed_at.is_(None)) if p["id"] in ids]
    # 直接分享给我的数据库行（我可能看不到整个数据库）
    mine = [f"user:{user.id}", *(f"group:{g}" for g in a.groups())]
    shared_rows = serialize.pages_where(db, Page.workspace_id == ws_id, Page.db_id.is_not(None), Page.trashed_at.is_(None),
                                        Page.id.in_(select(PagePermission.page_id).where(PagePermission.principal.in_(mine))), limit=200)
    a.mask(shared_rows)
    favs = db.execute(select(Favorite.page_id, Favorite.position).join(Page, Page.id == Favorite.page_id)
                      .where(Favorite.user_id == user.id, Page.workspace_id == ws_id, Page.trashed_at.is_(None)).order_by(Favorite.position)).all()
    recents = db.execute(select(Visit.page_id, Visit.visited_at).join(Page, Page.id == Visit.page_id)
                         .where(Visit.user_id == user.id, Page.workspace_id == ws_id, Page.trashed_at.is_(None)).order_by(Visit.visited_at.desc()).limit(30)).all()
    extra = [i for i in {p for p, _ in (*favs, *recents)} if i not in ids]
    a.preload(extra)
    extra = [i for i in extra if a.role(i) > NONE and not a.trashed(i)]
    known = ids | {p["id"] for p in shared_rows}
    rows = a.mask([p for part in chunks([i for i in extra if i not in known]) for p in serialize.pages_where(db, Page.id.in_(part))])
    visible = known | set(extra)
    return fast({
        "workspace": {"id": w.id, "name": w.name, "icon": w.icon, "settings": w.settings or {}, "role": role, "created_at": w.created_at},
        "members": member_list(db, ws_id, emails=role != "guest"), "emojis": emoji_list(db, ws_id),
        "groups": group_list(db, ws_id), "teamspaces": teamspace_list(db, ws_id, a),
        "pages": pages, "rows": shared_rows + rows, "shared_rows": [p["id"] for p in shared_rows],
        "favorites": [{"page_id": p, "position": pos} for p, pos in favs if p in visible],
        "recents": [{"page_id": p, "visited_at": v} for p, v in recents if p in visible],
        "unread": unread_count(db, user.id, ws_id),
        "roles": {i: ROLE_NAMES[a.role(i)] for i in ids if a.role(i) < ROLES["full"]},
    })


class WsCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    locale: str = "zh"


@router.post("/workspaces")
def ws_create(body: WsCreate, user: CurUser):
    with write_session() as db:
        if not user.is_admin and not settings.get(db, "allow_workspace_create"):
            raise forbidden("workspace creation disabled")
        return {"id": create_workspace(db, user, body.name.strip() or user.name, body.locale).id}


class WsPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    icon: str | None = Field(None, max_length=500)
    settings: dict | None = None


@router.patch("/workspaces/{ws_id}")
def ws_update(ws_id: str, body: WsPatch, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin")
        w = db.get(Workspace, ws_id)
        if body.name and body.name.strip() and body.name.strip() != w.name:
            audit.log(db, ws_id, user.id, "workspace.rename", name=body.name.strip(), old=w.name)
            w.name = body.name.strip()
        if "icon" in body.model_fields_set:
            w.icon = body.icon or None
        if body.settings is not None:
            if "no_export" in body.settings and bool(body.settings["no_export"]) != bool((w.settings or {}).get("no_export")):
                audit.log(db, ws_id, user.id, "workspace.no_export", on=bool(body.settings["no_export"]))
            w.settings = {k: v for k, v in {**(w.settings or {}), **body.settings}.items() if v is not None}
        events.emit(db, f"ws:{ws_id}", {"type": "workspace", "workspace": {"id": w.id, "name": w.name, "icon": w.icon, "settings": w.settings}})
    return {"ok": True}


class EmojiBody(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    file_id: str


@router.post("/workspaces/{ws_id}/emojis")
def emoji_add(ws_id: str, body: EmojiBody, user: CurUser):
    name = re.sub(r"[\s:：]+", "_", body.name.strip()).strip("_").lower()
    if not name:
        raise bad("name_required")
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin", "member")
        f = db.get(File, body.file_id)
        # 表情图片谁都能看（公开页面要用），所以只认本人刚上传的图片，不能借此把别人的文件公开出去
        if f is None or f.workspace_id != ws_id or f.created_by != user.id or not f.mime.startswith("image/"):
            raise bad("invalid_value", "file")
        if db.scalar(select(CustomEmoji.id).where(CustomEmoji.workspace_id == ws_id, CustomEmoji.name == name, CustomEmoji.removed_at.is_(None))):
            raise ApiError(409, "emoji_taken")
        e = CustomEmoji(id=new_id(), workspace_id=ws_id, name=name, url=url_of(f), created_by=user.id, created_at=now())
        db.add(e)
        db.flush()
        _emojis_changed(db, ws_id)
        return {"id": e.id, "name": e.name, "url": e.url, "created_by": e.created_by}


@router.delete("/workspaces/{ws_id}/emojis/{eid}")
def emoji_remove(ws_id: str, eid: str, user: CurUser):
    with write_session() as db:
        role = Access(db, user.id).require_member(ws_id)
        e = db.get(CustomEmoji, eid)
        if e is None or e.workspace_id != ws_id or e.removed_at:
            raise not_found("emoji")
        if e.created_by != user.id and role not in ("owner", "admin"):
            raise forbidden()
        e.removed_at = now()
        db.flush()
        _emojis_changed(db, ws_id)
    return {"ok": True}


def _emojis_changed(db, ws_id: str) -> None:
    events.emit(db, f"ws:{ws_id}", {"type": "emojis", "emojis": emoji_list(db, ws_id)})


class WsDelete(BaseModel):
    confirm: str


@router.post("/workspaces/{ws_id}/delete")
def ws_delete(ws_id: str, body: WsDelete, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner")
        w = db.get(Workspace, ws_id)
        if body.confirm != w.name:
            raise bad("confirm_mismatch")
        from ..ops import purge
        audit.log(db, None, user.id, "server.workspace_delete", name=w.name)
        purge(db, list(db.scalars(select(Page.id).where(Page.workspace_id == ws_id))))
        db.execute(delete(Workspace).where(Workspace.id == ws_id))
        events.emit(db, f"ws:{ws_id}", {"type": "workspace_deleted"})
    return {"ok": True}


# ── 成员 ─────────────────────────────────────────────────
class MemberPatch(BaseModel):
    role: str


def _owner_count(db, ws_id):
    return db.scalar(select(func.count()).select_from(Member).where(Member.workspace_id == ws_id, Member.role == "owner"))


@router.patch("/workspaces/{ws_id}/members/{uid}")
def member_update(ws_id: str, uid: str, body: MemberPatch, user: CurUser):
    if body.role not in WS_ROLES:
        raise bad("invalid_role")
    with write_session() as db:
        mine = Access(db, user.id).require_member(ws_id, "owner", "admin")
        m = db.get(Member, (ws_id, uid))
        if m is None:
            raise not_found("member")
        if mine != "owner" and "owner" in (m.role, body.role):
            raise forbidden("owner only")
        if m.role == "owner" and body.role != "owner" and _owner_count(db, ws_id) <= 1:
            raise bad("last_owner")
        if m.role == "guest" and body.role != "guest":
            join_defaults(db, ws_id, uid)
        if m.role != body.role:
            audit.log(db, ws_id, user.id, "member.role", user=uid, role=body.role, old=m.role)
        m.role = body.role
        if body.role not in ("owner", "admin"):
            db.execute(delete(Invite).where(Invite.workspace_id == ws_id, Invite.created_by == uid, Invite.page_id.is_(None)))
        events.emit(db, f"ws:{ws_id}", {"type": "members"})
        events.emit(db, f"ws:{ws_id}", {"type": "perms"})
    return {"ok": True}


@router.delete("/workspaces/{ws_id}/members/{uid}")
def member_remove(ws_id: str, uid: str, user: CurUser):
    with write_session() as db:
        a = Access(db, user.id)
        mine = a.require_member(ws_id)
        m = db.get(Member, (ws_id, uid))
        if m is None:
            raise not_found("member")
        if uid != user.id and (mine not in ("owner", "admin") or (m.role == "owner" and mine != "owner")):
            raise forbidden()
        if m.role == "owner" and _owner_count(db, ws_id) <= 1:
            raise bad("last_owner")
        audit.log(db, ws_id, user.id, "member.remove", user=uid)
        db.delete(m)
        # 离开的人不再是自己页面的主人：他共享出来的根页面交给执行移除的人（自己退出时交给工作区所有者），没共享过的原样封存，回来还在
        heir = user.id if uid != user.id else db.scalar(select(Member.user_id).where(Member.workspace_id == ws_id, Member.role == "owner", Member.user_id != uid).order_by(Member.created_at).limit(1))
        db.execute(update(Page).where(Page.workspace_id == ws_id, Page.owner_id == uid, Page.parent_id.is_(None), Page.id.in_(select(PagePermission.page_id).where(PagePermission.principal != f"user:{uid}"))).values(owner_id=heir, rev=Page.rev + 1)
                   .execution_options(synchronize_session=False))
        # 他发出的邀请链接一起作废，免得自己再用它进来；他建的自动化停用，不再往他填的地址发东西
        db.execute(delete(Invite).where(Invite.workspace_id == ws_id, Invite.created_by == uid))
        db.execute(update(Automation).where(Automation.created_by == uid, Automation.enabled.is_(True), Automation.database_id.in_(select(Page.id).where(Page.workspace_id == ws_id))).values(enabled=False, last_error="creator_no_access").execution_options(synchronize_session=False))
        # 清掉所有残留授权，重新加入时不会意外恢复旧权限
        ws_pages = select(Page.id).where(Page.workspace_id == ws_id)
        db.execute(delete(PagePermission).where(PagePermission.principal == f"user:{uid}", PagePermission.page_id.in_(ws_pages)))
        db.execute(delete(TeamspaceMember).where(TeamspaceMember.user_id == uid, TeamspaceMember.teamspace_id.in_(select(Teamspace.id).where(Teamspace.workspace_id == ws_id))))
        db.execute(delete(GroupMember).where(GroupMember.user_id == uid, GroupMember.group_id.in_(select(Group.id).where(Group.workspace_id == ws_id))))
        events.emit(db, f"ws:{ws_id}", {"type": "members"})
        events.emit(db, f"ws:{ws_id}", {"type": "perms"})
        events.emit(db, f"user:{uid}", {"type": "removed", "workspace_id": ws_id})
    return {"ok": True}


class InviteCreate(BaseModel):
    role: str = "member"
    email: str | None = None
    page_id: str | None = None
    page_role: str | None = None
    days: int = Field(7, ge=1, le=365)
    max_uses: int = Field(0, ge=0, le=10000)


def _invite_json(i: Invite) -> dict:
    return {"id": i.id, "token": i.token, "role": i.role, "email": i.email, "page_id": i.page_id, "page_role": i.page_role, "created_at": i.created_at, "expires_at": i.expires_at, "max_uses": i.max_uses, "uses": i.uses}


@router.get("/workspaces/{ws_id}/invites")
def invites(ws_id: str, db: Db, user: CurUser):
    Access(db, user.id).require_member(ws_id, "owner", "admin")
    return [_invite_json(i) for i in db.scalars(select(Invite).where(Invite.workspace_id == ws_id, Invite.expires_at > now()).order_by(Invite.created_at.desc()))]


@router.post("/workspaces/{ws_id}/invites")
def invite_create(ws_id: str, body: InviteCreate, user: CurUser):
    if body.role not in ("admin", "member", "guest"):
        raise bad("invalid_role")
    with write_session() as db:
        a = Access(db, user.id)
        a.require_member(ws_id, *(("owner", "admin", "member") if body.page_id and body.role == "guest" else ("owner", "admin")))
        if body.page_id:
            a.require(body.page_id, ROLES["full"])
            if a.node(body.page_id).workspace_id != ws_id:
                raise not_found()
            if body.page_role not in ROLES:
                raise bad("invalid_role")
        i = Invite(id=new_id(), workspace_id=ws_id, token=secrets.token_urlsafe(24), email=(body.email or "").strip().lower() or None, role=body.role, page_id=body.page_id, page_role=body.page_role,
                   created_by=user.id, created_at=now(), expires_at=now() + body.days * 86_400_000, max_uses=1 if body.email else body.max_uses, uses=0)
        db.add(i)
        audit.log(db, ws_id, user.id, "member.invite", role=body.role, email=i.email, page=body.page_id)
        db.flush()
        return _invite_json(i)


@router.delete("/workspaces/{ws_id}/invites/{iid}")
def invite_delete(ws_id: str, iid: str, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin")
        i = db.get(Invite, iid)
        if i and i.workspace_id == ws_id:
            audit.log(db, ws_id, user.id, "member.uninvite", role=i.role, email=i.email)
            db.delete(i)
    return {"ok": True}


# ── 用户组 ───────────────────────────────────────────────
class GroupBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    icon: str | None = None
    members: list[str] = []


def _save_group(db, ws_id: str, g: Group, body: GroupBody) -> None:
    g.name, g.icon = body.name.strip(), body.icon
    valid = set(db.scalars(select(Member.user_id).where(Member.workspace_id == ws_id)))
    db.execute(delete(GroupMember).where(GroupMember.group_id == g.id))
    for u in set(body.members) & valid:
        db.add(GroupMember(group_id=g.id, user_id=u))
    events.emit(db, f"ws:{ws_id}", {"type": "members"})
    events.emit(db, f"ws:{ws_id}", {"type": "perms"})


@router.post("/workspaces/{ws_id}/groups")
def group_create(ws_id: str, body: GroupBody, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin")
        g = Group(id=new_id(), workspace_id=ws_id, name=body.name)
        db.add(g)
        db.flush()
        _save_group(db, ws_id, g, body)
        audit.log(db, ws_id, user.id, "group.create", name=g.name)
        return {"id": g.id}


@router.put("/workspaces/{ws_id}/groups/{gid}")
def group_update(ws_id: str, gid: str, body: GroupBody, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin")
        g = db.get(Group, gid)
        if g is None or g.workspace_id != ws_id:
            raise not_found("group")
        old = set(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == gid)))
        _save_group(db, ws_id, g, body)
        db.flush()
        new = set(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == gid)))
        if old != new:
            audit.log(db, ws_id, user.id, "group.members", name=g.name, added=len(new - old), removed=len(old - new))
    return {"ok": True}


@router.delete("/workspaces/{ws_id}/groups/{gid}")
def group_delete(ws_id: str, gid: str, user: CurUser):
    with write_session() as db:
        Access(db, user.id).require_member(ws_id, "owner", "admin")
        g = db.get(Group, gid)
        if g is None or g.workspace_id != ws_id:
            raise not_found("group")
        db.execute(delete(PagePermission).where(PagePermission.principal == f"group:{gid}"))
        audit.log(db, ws_id, user.id, "group.delete", name=g.name)
        db.delete(g)
        events.emit(db, f"ws:{ws_id}", {"type": "members"})
        events.emit(db, f"ws:{ws_id}", {"type": "perms"})
    return {"ok": True}


# ── 团队空间 ─────────────────────────────────────────────
class TeamspaceBody(BaseModel):
    name: str | None = Field(None, max_length=100)
    icon: str | None = Field(None, max_length=500)
    description: str | None = Field(None, max_length=2000)
    access: str | None = None
    default_role: str | None = None
    auto_join: bool | None = None
    position: str | None = None


def _apply_ts(t: Teamspace, body: TeamspaceBody) -> None:
    if body.name and body.name.strip():
        t.name = body.name.strip()
    if "icon" in body.model_fields_set:
        t.icon = body.icon or None
    if "description" in body.model_fields_set:
        t.description = body.description or None
    if body.access:
        if body.access not in ("open", "closed", "private"):
            raise bad("invalid_value")
        t.access = body.access
    if body.default_role:
        if body.default_role not in ROLES:
            raise bad("invalid_role")
        t.default_role = body.default_role
    if body.auto_join is not None:
        t.auto_join = body.auto_join
    if body.position:
        t.position = body.position[:200]


@router.post("/workspaces/{ws_id}/teamspaces")
def ts_create(ws_id: str, body: TeamspaceBody, user: CurUser):
    if not (body.name or "").strip():
        raise bad("name_required")
    with write_session() as db:
        if Access(db, user.id).require_member(ws_id) == "guest":
            raise forbidden()
        last = db.scalar(select(func.max(Teamspace.position)).where(Teamspace.workspace_id == ws_id))
        t = Teamspace(id=new_id(), workspace_id=ws_id, name=body.name, access="open", default_role="full", position=pos_between(last, None), created_by=user.id, created_at=now())
        _apply_ts(t, body)
        db.add(t)
        db.flush()
        db.add(TeamspaceMember(teamspace_id=t.id, user_id=user.id, role="owner"))
        audit.log(db, ws_id, user.id, "teamspace.create", name=audit.space(t), access=t.access)
        events.emit(db, f"ws:{ws_id}", {"type": "members"})
        return {"id": t.id}


def _ts_admin(db, ws_id: str, tid: str, user) -> Teamspace:
    a = Access(db, user.id)
    role = a.require_member(ws_id)
    t = db.get(Teamspace, tid)
    if t is None or t.workspace_id != ws_id:
        raise not_found("teamspace")
    m = db.get(TeamspaceMember, (tid, user.id))
    if not (m and m.role == "owner") and not (role in ("owner", "admin") and t.access != "private"):
        raise forbidden("teamspace owner only")
    return t


def _ts_changed(db, ws_id):
    events.emit(db, f"ws:{ws_id}", {"type": "members"})
    events.emit(db, f"ws:{ws_id}", {"type": "perms"})


@router.patch("/workspaces/{ws_id}/teamspaces/{tid}")
def ts_update(ws_id: str, tid: str, body: TeamspaceBody, user: CurUser):
    with write_session() as db:
        t = _ts_admin(db, ws_id, tid, user)
        old = (t.access, t.default_role)
        _apply_ts(t, body)
        if (t.access, t.default_role) != old:
            audit.log(db, ws_id, user.id, "teamspace.access", name=audit.space(t), access=t.access, role=t.default_role)
        _ts_changed(db, ws_id)
    return {"ok": True}


@router.delete("/workspaces/{ws_id}/teamspaces/{tid}")
def ts_delete(ws_id: str, tid: str, user: CurUser):
    """删除团队空间：里面的页面移入回收站（归删除者），不会直接消失。"""
    with write_session() as db:
        t = _ts_admin(db, ws_id, tid, user)
        for p in db.scalars(select(Page).where(Page.teamspace_id == tid, Page.parent_id.is_(None)).with_for_update()):
            p.teamspace_id, p.owner_id = None, user.id
            if not p.trashed_at:
                p.trashed_at, p.trashed_by = now(), user.id
        audit.log(db, ws_id, user.id, "teamspace.delete", name=audit.space(t))
        db.delete(t)
        _ts_changed(db, ws_id)
    return {"ok": True}


class TsMember(BaseModel):
    user_id: str
    role: str = "member"


@router.put("/workspaces/{ws_id}/teamspaces/{tid}/members")
def ts_member_set(ws_id: str, tid: str, body: TsMember, user: CurUser):
    if body.role not in ("owner", "member"):
        raise bad("invalid_role")
    with write_session() as db:
        t = db.get(Teamspace, tid)
        self_join = t is not None and t.workspace_id == ws_id and body.user_id == user.id and t.access == "open" and body.role == "member" and Access(db, user.id).require_member(ws_id) != "guest"
        if not self_join:
            _ts_admin(db, ws_id, tid, user)
        if db.get(Member, (ws_id, body.user_id)) is None:
            raise not_found("member")
        m = db.get(TeamspaceMember, (tid, body.user_id))
        if not m or not (self_join or m.role == body.role):
            audit.log(db, ws_id, user.id, "teamspace.member", name=audit.space(db.get(Teamspace, tid)), user=body.user_id, role=body.role)
        if m:
            if not self_join:
                m.role = body.role
        else:
            db.add(TeamspaceMember(teamspace_id=tid, user_id=body.user_id, role=body.role))
        _ts_changed(db, ws_id)
    return {"ok": True}


@router.delete("/workspaces/{ws_id}/teamspaces/{tid}/members/{uid}")
def ts_member_remove(ws_id: str, tid: str, uid: str, user: CurUser):
    with write_session() as db:
        t = db.get(Teamspace, tid) if uid == user.id else _ts_admin(db, ws_id, tid, user)
        if t is None or t.workspace_id != ws_id:
            raise not_found("teamspace")
        m = db.get(TeamspaceMember, (tid, uid))
        if m and m.role == "owner" and (db.scalar(select(func.count()).select_from(TeamspaceMember).where(TeamspaceMember.teamspace_id == tid, TeamspaceMember.role == "owner")) or 0) <= 1:
            raise bad("last_owner")
        if m:
            audit.log(db, ws_id, user.id, "teamspace.unmember", name=audit.space(t), user=uid)
            db.delete(m)
        _ts_changed(db, ws_id)
    return {"ok": True}
