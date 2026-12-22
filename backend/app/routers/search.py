"""搜索与网址预览。"""
import re
import time
from html import unescape

from fastapi import APIRouter
from sqlalchemy import select

from .. import fts, net, settings
from ..deps import CurUser, Db
from ..errors import ApiError, bad
from ..models import Page, PageText, Visit
from ..perms import VIEW, Access, chunks
from ..util import fast, normalize, now, snippet

router = APIRouter(prefix="/api")
DAY = 86_400_000


@router.get("/workspaces/{ws_id}/search")
def search(ws_id: str, db: Db, user: CurUser, q: str = "", title_only: bool = False, created_by: str | None = None, within: str | None = None, days: int | None = None, kind: str | None = None, sort: str = "best", limit: int = 30, archived: bool = False):
    a = Access(db, user.id)
    a.require_member(ws_id)
    limit = max(1, min(limit, 100))
    if q.strip():
        score = dict(fts.search(db, ws_id, q, 400, title_only))
    else:  # 只选了筛选条件、没输入关键词：按最近编辑列出
        where = [Page.workspace_id == ws_id, Page.trashed_at.is_(None)]
        if created_by:
            where.append(Page.created_by == created_by)
        if kind == "row":
            where.append(Page.db_id.is_not(None))
        elif kind in ("page", "database"):
            where.append(Page.kind == kind)
        score = {i: 0.0 for i in db.scalars(select(Page.id).where(*where).order_by(Page.updated_at.desc()).limit(400))}
    if not score:
        return {"total": 0, "results": []}
    ids = list(score)
    cols = (Page.id, Page.title, Page.icon, Page.kind, Page.parent_id, Page.db_id, Page.updated_at, Page.created_at, Page.created_by)
    rows = {r.id: r._asdict() for part in chunks(ids) for r in db.execute(select(*cols).where(Page.id.in_(part), Page.is_template.is_(False)))}
    a.preload(rows)
    visits = dict(db.execute(select(Visit.page_id, Visit.visited_at).where(Visit.user_id == user.id, Visit.page_id.in_(ids[:400]))).all())
    nq, t = normalize(q).strip(), now()
    out = []
    for pid, p in rows.items():
        if created_by and p["created_by"] != created_by or kind == "page" and p["kind"] != "page" or kind == "database" and p["kind"] != "database" or kind == "row" and not p["db_id"]:
            continue
        if days and p["updated_at"] < t - days * DAY:
            continue
        if a.role(pid) < VIEW or a.trashed(pid) or a.archived(pid) and not archived or (within and not _inside(a, pid, within)):
            continue
        title = normalize(p["title"])
        s = score[pid]
        s += 60 if title == nq else 25 if title.startswith(nq) else 12 if nq in title else 0
        s += 6 * max(0, 1 - (t - p["updated_at"]) / (60 * DAY)) + (6 * max(0, 1 - (t - visits[pid]) / (30 * DAY)) if pid in visits else 0)
        out.append((s if sort == "best" else p["updated_at"] if sort == "updated" else p["created_at"], p))
    out.sort(key=lambda x: -x[0])
    top = [p for _, p in out[:limit]]
    texts = dict(db.execute(select(PageText.page_id, PageText.text).where(PageText.page_id.in_([p["id"] for p in top]))).all())
    paths = {p["id"]: _path(a, p) for p in top}
    names = {i: {"id": i, "title": t, "icon": c} for i, t, c in db.execute(select(Page.id, Page.title, Page.icon).where(Page.id.in_({i for l in paths.values() for i in l})))}
    return fast({"total": len(out), "results": [{**{k: p[k] for k in ("id", "title", "icon", "kind", "parent_id", "db_id", "updated_at", "created_by")}, "snippet": snippet(texts.get(p["id"], ""), q),
                                                 "path": [names[i] for i in paths[p["id"]] if i in names]} for p in top]})


def _inside(a: Access, pid: str, root: str) -> bool:
    seen = set()
    while pid and pid not in seen:
        if pid == root:
            return True
        seen.add(pid)
        n = a.node(pid)
        pid = n.parent_id if n else None
    return False


def _path(a: Access, p: dict) -> list[str]:
    out, cur, seen = [], p["parent_id"], set()
    while cur and cur not in seen and len(out) < 6:
        seen.add(cur)
        if a.role(cur) >= VIEW:
            out.append(cur)
        n = a.node(cur)
        cur = n.parent_id if n else None
    return out[::-1]


# ── 网址预览 ─────────────────────────────────────────────
_cache: dict[str, tuple[float, dict]] = {}
# 网页内容来自外部，正则都写成不会回溯放大的形式：标签长度封顶，且遇到下一个 < 就停
_META = re.compile(r"<meta\s[^<>]{0,4000}>", re.I)
_LINK = re.compile(r"<link\s[^<>]{0,4000}>", re.I)
_ATTR = re.compile(r"""(?<![a-zA-Z:_-])([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+))""")


def _attrs(tag: str) -> dict[str, str]:
    return {k.lower(): (a or b or c) for k, _, a, b, c in _ATTR.findall(tag)}


def _title(html: str) -> str:
    a = re.search(r"<title", html, re.I)
    i = html.find(">", a.end()) if a else -1
    b = re.compile(r"</title", re.I).search(html, i) if i >= 0 else None
    return unescape(html[i + 1:b.start()]).strip() if b else ""


@router.get("/unfurl")
def unfurl(url: str, db: Db, user: CurUser):
    if not re.match(r"^https?://", url) or len(url) > 2000:
        raise bad("invalid_url")
    if not settings.get(db, "link_preview"):
        return {"url": url}
    hit = _cache.get(url)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    private = settings.get(db, "webhook_allow_private")
    db.commit()  # 抓网页可能要等十几秒，先把数据库连接还回去
    try:
        final, headers, body, status = net.fetch("GET", url, allow_private=private, max_bytes=600_000, headers={"Accept": "text/html,*/*;q=0.5"})
    except ApiError:
        return {"url": url}
    out = {"url": url}
    if status < 400 and "html" in headers.get("content-type", ""):
        from urllib.parse import urljoin
        m = re.search(rb"charset=[\"']?([\w-]+)", headers.get("content-type", "").encode() + body[:3000], re.I)
        try:
            html = body.decode(m.group(1).decode() if m else "utf-8", "replace")
        except LookupError:
            html = body.decode("utf-8", "replace")
        meta = {}
        for tag in _META.findall(html):
            attrs = _attrs(tag)
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content"):
                meta.setdefault(key.lower(), unescape(attrs["content"]).strip())
        title = meta.get("og:title") or meta.get("twitter:title") or _title(html)
        out |= {"title": title[:300], "description": (meta.get("og:description") or meta.get("description") or "")[:500], "site": meta.get("og:site_name", "")[:100]}
        img = meta.get("og:image") or meta.get("twitter:image")
        if img:
            out["image"] = urljoin(final, img)[:1000]
        icon = next((a["href"] for a in map(_attrs, _LINK.findall(html)) if a.get("href") and a.get("rel", "").lower() in ("icon", "shortcut icon")), "/favicon.ico")
        out["icon"] = urljoin(final, unescape(icon))[:1000]
        if (headers.get("x-frame-options") or "").lower() in ("deny", "sameorigin") or "frame-ancestors" in (headers.get("content-security-policy") or ""):
            out["no_embed"] = True
    if len(_cache) > 2000:
        _cache.clear()
    _cache[url] = (time.monotonic() + 3600, out)
    return out
