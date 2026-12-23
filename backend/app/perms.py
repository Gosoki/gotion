"""权限计算。

规则：从页面向上走，沿途对当前用户生效的授权取最大值；遇到 inherit=False 的页面停止继承。
走到根页面时，再叠加它所在的团队空间 / 私人区的基础权限。

数据库还可以设「条目规则」（settings.row_access）：人员属性里有我、或由我创建的条目，按规则给我更高的权限；
打开 restrict 后，不能改结构的人只看得到规则命中的条目。规则只对本来就能打开这个数据库的登录用户生效。

数据库的列也能单独设限（列配置 config.restrict）：locked = 只有能改结构的人改得了，hidden = 只有他们看得见。
凡是把行或列交给用户的地方都要经过 mask() / hidden()，写入由 Tx._set_props 检查。
"""
from collections import defaultdict

from sqlalchemy import and_, literal, select

from .errors import ApiError, forbidden, not_found
from .models import DbProperty, Group, GroupMember, Member, Page, PagePermission, Teamspace, TeamspaceMember, Workspace

NONE, VIEW, COMMENT, CONTENT, EDIT, FULL = range(6)
ROLES = {"view": VIEW, "comment": COMMENT, "content": CONTENT, "edit": EDIT, "full": FULL}
ROLE_NAMES = {v: k for k, v in ROLES.items()}
MAX_DEPTH = 100  # 页面最多嵌套的层数；下面两个递归查询能走 200 层，留足余量


def ancestors_cte(ids):
    """给定一批页面，递归取出它们以及全部祖先的 id。"""
    base = select(Page.id, Page.parent_id, literal(0).label("depth")).where(Page.id.in_(ids)).cte("chain", recursive=True)
    return base.union(select(Page.id, Page.parent_id, base.c.depth + 1).join(base, Page.id == base.c.parent_id).where(base.c.depth < 200))


def descendants_cte(ids):
    base = select(Page.id, literal(0).label("depth")).where(Page.id.in_(ids)).cte("subtree", recursive=True)
    return base.union_all(select(Page.id, base.c.depth + 1).join(base, Page.parent_id == base.c.id).where(base.c.depth < 200))


def chunks(seq, n=500):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


class _Node:
    __slots__ = ("id", "workspace_id", "parent_id", "db_id", "inherit", "teamspace_id", "owner_id", "trashed_at", "archived_at", "kind")

    def __init__(self, row):
        for k, v in zip(self.__slots__, row):
            setattr(self, k, v)


class Access:
    """一个用户（或匿名访客）的权限视角，请求内缓存。"""

    def __init__(self, db, user_id: str | None):
        self.db, self.user_id = db, user_id
        self._nodes: dict[str, _Node | None] = {}
        self._perms: dict[str, list[tuple[str, int]]] = {}
        self._roles: dict[str, int] = {}
        self._member: dict[str, str | None] = {}
        self._ts: dict[str, tuple | None] = {}
        self._groups: set[str] | None = None
        self._rules: dict[str, tuple[bool, list] | None] = {}  # 数据库 id -> (只看相关条目, [(属性 id 或 created_by, 权限)])
        self._facts: dict[str, tuple] = {}  # 受规则约束的行 -> (props, 创建者, 是否模板)
        self._cols: dict[str, dict[str, str]] = {}  # 数据库 id -> {设了限制的列: locked / hidden}

    # ── 基础数据 ──
    def member_role(self, ws_id: str) -> str | None:
        if self.user_id is None:
            return None
        if ws_id not in self._member:
            m = self.db.get(Member, (ws_id, self.user_id))
            self._member[ws_id] = m.role if m else None
        return self._member[ws_id]

    def groups(self) -> set[str]:
        if self._groups is None:
            self._groups = set(self.db.scalars(select(GroupMember.group_id).join(Group, Group.id == GroupMember.group_id)
                                               .where(GroupMember.user_id == self.user_id))) if self.user_id else set()
        return self._groups

    def teamspace_role(self, ts_id: str) -> int:
        if ts_id not in self._ts:
            self._load_teamspaces(Teamspace.id == ts_id)
            self._ts.setdefault(ts_id, None)
        info = self._ts[ts_id]
        if info is None or self.user_id is None:
            return NONE
        ws_id, access, default_role, mine = info
        role = self.member_role(ws_id)
        if role is None:
            return NONE
        if mine == "owner":
            return FULL
        if role in ("owner", "admin") and access != "private":
            return FULL
        if mine or (access == "open" and role != "guest"):
            return ROLES[default_role]
        return NONE

    def _load_teamspaces(self, where) -> None:
        for r in self.db.execute(select(Teamspace.id, Teamspace.workspace_id, Teamspace.access, Teamspace.default_role, TeamspaceMember.role)
                                 .outerjoin(TeamspaceMember, and_(TeamspaceMember.teamspace_id == Teamspace.id, TeamspaceMember.user_id == self.user_id)).where(where)):
            self._ts[r[0]] = tuple(r[1:])

    # ── 页面 ──
    def preload(self, ids) -> None:
        """一次性把这批页面及其祖先链、授权记录全部读入缓存。"""
        missing = [i for i in set(ids) if i and i not in self._nodes]
        cols = [getattr(Page, s) for s in _Node.__slots__]
        for part in chunks(missing):
            chain = ancestors_cte(part)
            fresh = defaultdict(list)
            for *row, principal, role in self.db.execute(select(*cols, PagePermission.principal, PagePermission.role)
                                                         .outerjoin(PagePermission, PagePermission.page_id == Page.id).where(Page.id.in_(select(chain.c.id)))):
                self._nodes[row[0]] = _Node(row)
                fresh[row[0]] += [(principal, ROLES.get(role, NONE))] if principal else []
            self._perms.update(fresh)
            for i in part:
                self._nodes.setdefault(i, None)
            self._load_rules([self._nodes[i] for i in fresh if self._nodes[i].db_id])

    def _load_rules(self, rows: list[_Node]) -> None:
        """这些行所在的数据库如果设了条目规则，把判断要用的值也读进来。"""
        for part in chunks({n.db_id for n in rows} - self._rules.keys()):
            self._rules.update(dict.fromkeys(part))
            for did, s in self.db.execute(select(Page.id, Page.settings).where(Page.id.in_(part))):
                conf = (s or {}).get("row_access")
                if conf:
                    live = set(self.db.scalars(select(DbProperty.id).where(DbProperty.database_id == did, DbProperty.type == "person", DbProperty.deleted_at.is_(None))))
                    self._rules[did] = bool(conf.get("restrict")), [(r["by"], ROLES[r["role"]]) for r in conf.get("rules") or [] if r["by"] == "created_by" or r["by"] in live]
        for part in chunks(n.id for n in rows if self._rules.get(n.db_id)):
            for pid, *facts in self.db.execute(select(Page.id, Page.props, Page.created_by, Page.is_template).where(Page.id.in_(part))):
                self._facts[pid] = tuple(facts)

    def guarded(self, did: str) -> bool:
        """这个数据库的条目要不要逐条判断（而不是一律等于数据库的权限）。"""
        if did not in self._rules:
            row = _Node([None] * len(_Node.__slots__))
            row.db_id = did
            self._load_rules([row])
        return self._rules[did] is not None

    def _by_rules(self, node: _Node, base: int) -> int:
        rules, facts = self._rules.get(node.db_id), self._facts.get(node.id)
        if not rules or facts is None or base == NONE or base >= EDIT or facts[2]:
            return base
        best = NONE if rules[0] else base
        for by, role in rules[1]:
            if self.user_id and role > best and (facts[1] == self.user_id if by == "created_by" else self.user_id in ((facts[0] or {}).get(by) or ())):
                best = role
        return best

    # ── 列 ──
    def _load_cols(self, dids) -> None:
        mode = DbProperty.config["restrict"].as_string()
        for part in chunks(set(dids) - self._cols.keys()):
            self._cols.update({d: {} for d in part})
            for did, pid, m in self.db.execute(select(DbProperty.database_id, DbProperty.id, mode).where(DbProperty.database_id.in_(part), mode.is_not(None))):
                self._cols[did][pid] = m

    def secret(self, did: str) -> bool:
        """有没有对一部分人隐藏的列（推送时要逐人过滤）。"""
        self._load_cols([did])
        return "hidden" in self._cols[did].values()

    def limits(self, did: str) -> dict[str, str]:
        """对这个人生效的列限制。能改结构的人不受限；被单独分享了一行的人仍然受限。"""
        self._load_cols([did])
        return self._cols[did] if self._cols[did] and self.role(did) < EDIT else {}

    def hidden(self, did: str) -> set[str]:
        return {k for k, m in self.limits(did).items() if m == "hidden"}

    def unseen(self, did: str | None, pid: str, cols) -> set[str]:
        """动态、讨论里提到的列有哪些不能给看。条目可能换过表，要按记录当时所在的 did 判断；
        那张表已经彻底删除时查不到哪些列隐藏过，只给能编辑这个条目的人看。"""
        if not did or not cols:
            return set()
        if self.node(did) is None:
            return set() if self.role(pid) >= EDIT else set(cols)
        return self.hidden(did) & set(cols)

    def mask(self, rows: list[dict]) -> list[dict]:
        """去掉这个人不该看到的列值。rows 是 serialize 出来的页面，可以来自不同的数据库。"""
        dids = {r["db_id"] for r in rows if r.get("db_id") and r.get("props")}
        self._load_cols(dids)
        hide = {d: h for d in dids if (h := self.hidden(d))}
        for r in rows:
            if r.get("db_id") in hide and r.get("props"):
                r["props"] = {k: v for k, v in r["props"].items() if k not in hide[r["db_id"]]}
        return rows

    def preload_tree(self, ws_id: str) -> list[str]:
        """一次读入整个工作区的页面树（不含数据库行），返回未进回收站的页面 id。"""
        cols = [getattr(Page, s) for s in _Node.__slots__]
        ids = []
        for row in self.db.execute(select(*cols).where(Page.workspace_id == ws_id, Page.db_id.is_(None))):
            self._nodes[row[0]] = n = _Node(row)
            self._perms[row[0]] = []
            if not n.trashed_at:
                ids.append(row[0])
        for pid, principal, role in self.db.execute(select(PagePermission.page_id, PagePermission.principal, PagePermission.role)
                                                    .join(Page, Page.id == PagePermission.page_id).where(Page.workspace_id == ws_id, Page.db_id.is_(None))):
            self._perms[pid].append((principal, ROLES.get(role, NONE)))
        self._load_teamspaces(Teamspace.workspace_id == ws_id)
        # 数据库行下面的子页：父行不在上面那批里，一次补齐，避免逐个查
        self.preload([n.parent_id for n in list(self._nodes.values()) if n and n.parent_id and n.parent_id not in self._nodes])
        return ids

    def node(self, pid: str) -> _Node | None:
        if pid not in self._nodes:
            self.preload([pid])
        return self._nodes.get(pid)

    def _explicit(self, node: _Node) -> int:
        best = NONE
        for principal, role in self._perms.get(node.id, ()):
            if role <= best:
                continue
            if principal == "public":
                ok = True
            elif self.user_id is None:
                ok = False
            elif principal == "workspace":
                ok = self.member_role(node.workspace_id) not in (None, "guest")
            elif principal.startswith("user:"):
                ok = principal[5:] == self.user_id
            else:
                ok = principal[6:] in self.groups()
            if ok:
                best = role
        return best

    def role(self, pid: str) -> int:
        # 先向上收集到根（或已算过的祖先），再自上而下结算。不用递归：嵌得再深也不会爆栈
        chain, seen, r = [], set(), NONE
        while pid and pid not in seen:
            if pid in self._roles:
                r = self._roles[pid]
                break
            seen.add(pid)
            node = self.node(pid)
            if node is None:
                break
            chain.append(node)
            pid = node.parent_id
        for node in reversed(chain):
            up, r = r, self._explicit(node)
            if node.inherit:
                up = up if node.parent_id else self.teamspace_role(node.teamspace_id) if node.teamspace_id else NONE
                r = max(r, self._by_rules(node, up) if node.db_id else up)
            if not node.parent_id and node.owner_id and node.owner_id == self.user_id and self.member_role(node.workspace_id):
                r = FULL
            self._roles[node.id] = r
        return r

    def root(self, pid: str) -> _Node | None:
        """所在的根页面：决定这一页属于哪个团队空间或谁的私人区。"""
        seen, last = set(), None
        while pid and pid not in seen:
            seen.add(pid)
            n = self.node(pid)
            if n is None:
                break
            last, pid = n, n.parent_id
        return last

    def depth(self, pid: str | None) -> int:
        n, seen = 0, set()
        while pid and pid not in seen:
            seen.add(pid)
            n += 1
            node = self.node(pid)
            pid = node.parent_id if node else None
        return n

    def trashed(self, pid: str) -> bool:
        """自己或任一祖先在回收站里。"""
        seen = set()
        while pid and pid not in seen:
            seen.add(pid)
            n = self.node(pid)
            if n is None or n.trashed_at:
                return True
            pid = n.parent_id
        return False

    def archived(self, pid: str) -> bool:
        """自己或任一祖先已归档。"""
        seen = set()
        while pid and pid not in seen:
            seen.add(pid)
            n = self.node(pid)
            if n is None or n.archived_at:
                return n is not None
            pid = n.parent_id
        return False

    def require(self, pid: str, need: int) -> int:
        node = self.node(pid)
        if node is None:
            raise not_found()
        r = self.role(pid)
        if r == NONE:
            raise not_found()  # 无权限与不存在同样回应，不泄露页面是否存在
        if r < need:
            raise forbidden(f"need {ROLE_NAMES[need]}")
        return r

    def require_live(self, pid: str, need: int = VIEW) -> int:
        """同 require；另外，移进回收站的页面只有能恢复它的人还看得到（公开链接、只读者随即失效）。"""
        r = self.require(pid, need)
        if r < CONTENT and self.trashed(pid):
            raise not_found()
        return r

    def outsider(self, pid: str) -> bool:
        """不是所在工作区的成员：匿名访客，或从公开链接进来的其他用户。"""
        n = self.node(pid)
        return n is None or self.member_role(n.workspace_id) is None

    def may_export(self, ws_id: str) -> None:
        """工作区限制了导出时，只有管理员能把内容整份带走。"""
        if (self.db.get(Workspace, ws_id).settings or {}).get("no_export") and self.member_role(ws_id) not in ("owner", "admin"):
            raise ApiError(403, "export_disabled")

    def require_member(self, ws_id: str, *roles: str) -> str:
        r = self.member_role(ws_id)
        if r is None:
            raise ApiError(404, "not_found", "workspace")
        if roles and r not in roles:
            raise forbidden("workspace role")
        return r

    def invalidate(self, ids=None) -> None:
        if ids is None:
            self._nodes.clear(); self._perms.clear(); self._roles.clear(); self._rules.clear(); self._facts.clear(); self._cols.clear()
        else:
            for i in ids:
                self._nodes.pop(i, None); self._perms.pop(i, None); self._facts.pop(i, None)
            self._roles.clear()
