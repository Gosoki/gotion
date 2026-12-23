"""数据模型。核心思想：一切皆页面——普通页面、数据库、数据库里的每一行都是 pages 表的一条记录。"""
from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column, object_session

from .db import Base, Id, JSONType, Ms, Pos

BigAuto = BigInteger().with_variant(Integer(), "sqlite")


def _fk(target: str, **kw):
    return mapped_column(Id, ForeignKey(target, ondelete="CASCADE"), **kw)


# ── 账号 ─────────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    avatar: Mapped[str | None] = mapped_column(String(500))
    password_hash: Mapped[str] = mapped_column(String(300))  # 空 = 没有密码，只能用通行密钥或单点登录
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[int] = mapped_column(Ms)
    disabled_at: Mapped[int | None] = mapped_column(Ms)


class UserSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # token 的 sha256，库泄露也无法直接登录
    user_id: Mapped[str] = _fk("users.id", index=True)
    created_at: Mapped[int] = mapped_column(Ms)
    last_seen_at: Mapped[int] = mapped_column(Ms)
    expires_at: Mapped[int] = mapped_column(Ms)
    user_agent: Mapped[str | None] = mapped_column(String(400))
    ip: Mapped[str | None] = mapped_column(String(64))


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    expires_at: Mapped[int] = mapped_column(Ms)


class Passkey(Base):
    """通行密钥（WebAuthn）。只存公钥，库泄露也登录不了。"""
    __tablename__ = "passkeys"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # 凭据 id 的 sha256，原文长度不定
    user_id: Mapped[str] = _fk("users.id", index=True)
    credential: Mapped[bytes] = mapped_column(LargeBinary)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[int] = mapped_column(Ms)
    last_used_at: Mapped[int | None] = mapped_column(Ms)


class Identity(Base):
    """单点登录的外部身份：以身份服务的地址加对方账号的固定编号为准，不看邮箱（邮箱会换人）。"""
    __tablename__ = "identities"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256(issuer + subject)
    user_id: Mapped[str] = _fk("users.id", index=True)
    issuer: Mapped[str] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[int] = mapped_column(Ms)


class AuthFlow(Base):
    """登录过程中跨两次请求的临时数据（挑战值、OIDC 的 state 等），只能用一次。"""
    __tablename__ = "auth_flows"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSONType)
    expires_at: Mapped[int] = mapped_column(Ms)


class Throttle(Base):
    __tablename__ = "throttles"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    reset_at: Mapped[int] = mapped_column(Ms)


# ── 工作区 ───────────────────────────────────────────────
class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    icon: Mapped[str | None] = mapped_column(String(500))
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)


class Member(Base):
    __tablename__ = "members"
    workspace_id: Mapped[str] = _fk("workspaces.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(16))  # owner / admin / member / guest
    created_at: Mapped[int] = mapped_column(Ms)


class Invite(Base):
    __tablename__ = "invites"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id", index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str | None] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(16))
    page_id: Mapped[str | None] = mapped_column(Id)  # 访客邀请：同时授予该页面权限
    page_role: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    expires_at: Mapped[int] = mapped_column(Ms)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0)


class CustomEmoji(Base):
    """工作区自定义表情。正文里存的是图片地址和名字；删除只是不再列出，已经用过的地方照常显示。"""
    __tablename__ = "custom_emojis"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id", index=True)
    name: Mapped[str] = mapped_column(String(50))
    url: Mapped[str] = mapped_column(String(500))
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    removed_at: Mapped[int | None] = mapped_column(Ms)


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id", index=True)
    name: Mapped[str] = mapped_column(String(100))
    icon: Mapped[str | None] = mapped_column(String(500))


class GroupMember(Base):
    __tablename__ = "group_members"
    group_id: Mapped[str] = _fk("groups.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True, index=True)


class Teamspace(Base):
    __tablename__ = "teamspaces"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id", index=True)
    name: Mapped[str] = mapped_column(String(100))
    icon: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    access: Mapped[str] = mapped_column(String(16), default="open")  # open / closed / private
    default_role: Mapped[str] = mapped_column(String(16), default="full")
    auto_join: Mapped[bool] = mapped_column(Boolean, default=False)  # 新成员加入工作区时自动进入
    position: Mapped[str] = mapped_column(Pos)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)


class TeamspaceMember(Base):
    __tablename__ = "teamspace_members"
    teamspace_id: Mapped[str] = _fk("teamspaces.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(16), default="member")  # owner / member


# ── 页面 ─────────────────────────────────────────────────
class Page(Base):
    __tablename__ = "pages"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id")
    parent_id: Mapped[str | None] = mapped_column(Id)
    db_id: Mapped[str | None] = mapped_column(Id)  # 非空表示它是该数据库的一行（此时 parent_id == db_id）
    kind: Mapped[str] = mapped_column(String(16), default="page")  # page / database
    title: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str | None] = mapped_column(String(500))
    cover: Mapped[str | None] = mapped_column(String(500))
    props: Mapped[dict] = mapped_column(JSONType, default=dict)
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    position: Mapped[str] = mapped_column(Pos)
    # 只在根页面上有意义：属于某个团队空间，或某人的私人区
    teamspace_id: Mapped[str | None] = mapped_column(Id)
    owner_id: Mapped[str | None] = mapped_column(Id)
    inherit: Mapped[bool] = mapped_column(Boolean, default=True)  # False = 不继承上级权限
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    num: Mapped[int | None] = mapped_column(Integer)  # 行：数据库内自增编号；数据库：下一个编号
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    updated_by: Mapped[str] = mapped_column(Id)
    updated_at: Mapped[int] = mapped_column(Ms)
    trashed_at: Mapped[int | None] = mapped_column(Ms)
    trashed_by: Mapped[str | None] = mapped_column(Id)
    archived_at: Mapped[int | None] = mapped_column(Ms)  # 归档：不再出现在侧边栏、搜索和表格里，随时可以取回
    rev: Mapped[int] = mapped_column(Integer, default=1)  # 每改一次加一：前端据此丢弃迟到的旧版本

    __table_args__ = (
        Index("ix_pages_parent", "parent_id"),
        Index("ix_pages_db", "db_id", "position"),
        Index("ix_pages_ws_kind", "workspace_id", "db_id", "trashed_at"),
        Index("ix_pages_ws_updated", "workspace_id", "updated_at"),
    )


@event.listens_for(Page, "before_update")
def _bump_rev(_, __, p: Page) -> None:
    if object_session(p).is_modified(p):
        p.rev += 1


class PagePermission(Base):
    __tablename__ = "page_permissions"
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    principal: Mapped[str] = mapped_column(String(64), primary_key=True)  # user:<id> / group:<id> / workspace / public
    role: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)

    __table_args__ = (Index("ix_perm_principal", "principal"),)


class Publish(Base):
    __tablename__ = "publishes"
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    indexable: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    expires_at: Mapped[int | None] = mapped_column(Ms, index=True)


class DbProperty(Base):
    """数据库属性。主键含 database_id，复制数据库时属性 id 不变，行数据/视图/公式都无需改写。"""
    __tablename__ = "db_properties"
    database_id: Mapped[str] = _fk("pages.id", primary_key=True)
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    description: Mapped[str | None] = mapped_column(Text)
    position: Mapped[str] = mapped_column(Pos)
    deleted_at: Mapped[int | None] = mapped_column(Ms)  # 软删除，列数据保留，可随时恢复


class DbView(Base):
    __tablename__ = "db_views"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    database_id: Mapped[str] = _fk("pages.id", index=True)
    host_id: Mapped[str | None] = mapped_column(Id, index=True)  # 非空：属于某个「链接视图」块
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    position: Mapped[str] = mapped_column(Pos)
    created_by: Mapped[str] = mapped_column(Id)


class Automation(Base):
    __tablename__ = "automations"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    database_id: Mapped[str] = _fk("pages.id", index=True)
    name: Mapped[str] = mapped_column(String(200))
    trigger: Mapped[dict] = mapped_column(JSONType)
    actions: Mapped[list] = mapped_column(JSONType)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    last_run_at: Mapped[int | None] = mapped_column(Ms)
    last_error: Mapped[str | None] = mapped_column(Text)


# ── 正文（Yjs CRDT）──────────────────────────────────────
class Doc(Base):
    """正文快照。页面正文 id == page_id；同步块有自己的 id，page_id 指向归属页面。"""
    __tablename__ = "docs"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", index=True)
    state: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)  # 可能有几 MB，用到才读
    updated_at: Mapped[int] = mapped_column(Ms)
    derived_seq: Mapped[int] = mapped_column(BigInteger, default=0)  # 已做派生（索引/链接）的最大 update id


class DocUpdate(Base):
    __tablename__ = "doc_updates"
    id: Mapped[int] = mapped_column(BigAuto, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = _fk("docs.id", index=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    user_id: Mapped[str | None] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)

    __table_args__ = ({"sqlite_autoincrement": True},)


class PageText(Base):
    """正文派生的纯文本，供搜索与摘要。"""
    __tablename__ = "page_texts"
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    text: Mapped[str] = mapped_column(Text, default="")


class PageLink(Base):
    __tablename__ = "page_links"
    source_id: Mapped[str] = _fk("pages.id", primary_key=True)
    target_id: Mapped[str] = mapped_column(Id, primary_key=True, index=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)  # page 正文链接 / prop 属性链接 / user 提及


class PageMerge(Base):
    """合并重复条目时改了什么，供撤销用。另一条彻底删除后跟着清掉。"""
    __tablename__ = "page_merges"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", index=True)  # 被并掉的那条
    into_id: Mapped[str] = _fk("pages.id", index=True)
    user_id: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    data: Mapped[dict] = mapped_column(JSONType)


class PageVersion(Base):
    __tablename__ = "page_versions"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    page_id: Mapped[str] = _fk("pages.id")
    title: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str | None] = mapped_column(String(500))
    props: Mapped[dict] = mapped_column(JSONType, default=dict)
    state: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)

    __table_args__ = (Index("ix_versions_page", "page_id", "created_at"),)


# ── 协作 ─────────────────────────────────────────────────
class Discussion(Base):
    __tablename__ = "discussions"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", index=True)
    anchor: Mapped[dict | None] = mapped_column(JSONType)  # Yjs 相对位置；空 = 整页评论
    quote: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    resolved_at: Mapped[int | None] = mapped_column(Ms)
    resolved_by: Mapped[str | None] = mapped_column(Id)


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    discussion_id: Mapped[str] = _fk("discussions.id", index=True)
    author_id: Mapped[str] = mapped_column(Id)
    body: Mapped[list] = mapped_column(JSONType)  # [{t:"text",v}, {t:"user",id}, {t:"page",id}]
    created_at: Mapped[int] = mapped_column(Ms)
    edited_at: Mapped[int | None] = mapped_column(Ms)


class Reaction(Base):
    __tablename__ = "reactions"
    comment_id: Mapped[str] = _fk("comments.id", primary_key=True)
    user_id: Mapped[str] = mapped_column(Id, primary_key=True)
    emoji: Mapped[str] = mapped_column(String(500), primary_key=True)  # 表情字符，或自定义表情的图片地址


class DiscussionMute(Base):
    """不再接收某个讨论串的回复通知；被点名时仍会通知。"""
    __tablename__ = "discussion_mutes"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    discussion_id: Mapped[str] = _fk("discussions.id", primary_key=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    workspace_id: Mapped[str] = _fk("workspaces.id")
    type: Mapped[str] = mapped_column(String(32))  # mention / comment / reply / assign / share / access / reminder / automation
    page_id: Mapped[str | None] = mapped_column(Id)
    actor_id: Mapped[str | None] = mapped_column(Id)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[int] = mapped_column(Ms)
    read_at: Mapped[int | None] = mapped_column(Ms)
    archived_at: Mapped[int | None] = mapped_column(Ms)

    __table_args__ = (Index("ix_notif_user", "user_id", "workspace_id", "archived_at", "created_at"),)


class Subscription(Base):
    """页面关注：off = 不通知，mentions = 仅提及，all = 全部评论。"""
    __tablename__ = "subscriptions"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    level: Mapped[str] = mapped_column(String(16))


class Favorite(Base):
    __tablename__ = "favorites"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    position: Mapped[str] = mapped_column(Pos)


class Visit(Base):
    __tablename__ = "visits"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    page_id: Mapped[str] = _fk("pages.id", primary_key=True)
    visited_at: Mapped[int] = mapped_column(Ms)
    count: Mapped[int] = mapped_column(Integer, default=1)


class Reminder(Base):
    __tablename__ = "reminders"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)  # <page>:<来源>:<user>
    page_id: Mapped[str] = _fk("pages.id", index=True)
    user_id: Mapped[str] = _fk("users.id")
    source: Mapped[str] = mapped_column(String(80))
    remind_at: Mapped[int] = mapped_column(Ms, index=True)
    sent_at: Mapped[int | None] = mapped_column(Ms)


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id")
    page_id: Mapped[str] = _fk("pages.id")
    db_id: Mapped[str | None] = mapped_column(Id)  # 当时所在的数据库；条目移走后，旧记录里的列仍属于原来那张表
    user_id: Mapped[str | None] = mapped_column(Id)
    type: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[int] = mapped_column(Ms)

    __table_args__ = (Index("ix_activity_page", "page_id", "created_at"), Index("ix_activity_db", "db_id", "created_at"))


# ── 文件 / 集成 / 实例设置 ───────────────────────────────
class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id")
    page_id: Mapped[str | None] = mapped_column(Id)
    name: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(150))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str | None] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str] = _fk("workspaces.id")
    user_id: Mapped[str] = _fk("users.id", index=True)
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    readonly: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[int] = mapped_column(Ms)
    last_used_at: Mapped[int | None] = mapped_column(Ms)


class AuditEntry(Base):
    """操作记录。操作人不设外键：账号没了，记录还在。"""
    __tablename__ = "audit_entries"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    workspace_id: Mapped[str | None] = mapped_column(Id, ForeignKey("workspaces.id", ondelete="CASCADE"))  # 空 = 整个服务器的事
    user_id: Mapped[str] = mapped_column(Id)
    action: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[int] = mapped_column(Ms, index=True)

    __table_args__ = (Index("ix_audit_ws", "workspace_id", "id"),)


class CalendarSource(Base):
    """总日历里显示的别处日历。私人日历的网址就是凭据，只给本人看。"""
    __tablename__ = "calendar_sources"
    id: Mapped[str] = mapped_column(Id, primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    color: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[int] = mapped_column(Ms)


class CalendarFeed(Base):
    """把数据库的一列日期订阅到外部日历。网址本身就是凭据，之后还要能再次复制，所以存原文；内容按订阅人的权限给。"""
    __tablename__ = "calendar_feeds"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    database_id: Mapped[str] = _fk("pages.id", index=True)
    prop_id: Mapped[str] = mapped_column(Id)
    created_at: Mapped[int] = mapped_column(Ms)
    last_used_at: Mapped[int | None] = mapped_column(Ms)

    __table_args__ = (UniqueConstraint("user_id", "database_id", "prop_id", name="uq_calendar_feed"),)


class Setting(Base):
    """实例级规则（注册开关、保留天数、上传上限等），在管理面板里编辑，即时生效。"""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONType)


class Outbox(Base):
    """跨进程事件中转：PostgreSQL NOTIFY 有 8KB 上限，放不下的正文存这里，通知只带 id。"""
    __tablename__ = "outbox"
    id: Mapped[int] = mapped_column(BigAuto, primary_key=True, autoincrement=True)
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[int] = mapped_column(Ms, index=True)
