"""全文搜索：SQLite 用 FTS5，PostgreSQL 用 tsvector。分词统一在 Python 侧做（见 util.search_tokens），中日文两字词也能精确命中。

PostgreSQL 里每个词前面都带上工作区的短码：同一个词在不同工作区是不同的索引项，
搜索只碰自己工作区的那一小段，全库再大也不变慢。向量由这里直接拼好，不经过数据库自带的分词。
"""
from sqlalchemy import bindparam, select, text

from . import config
from .perms import chunks
from .util import query_terms, search_tokens

MAX_INDEX_CHARS = 400_000
VERSION = 2  # 索引格式有变就加一，启动后在后台整体重建（见 jobs.rebuild_index）
MAX_WORD = 200  # 单个词最长 2KB，再长的截断（多半是编码串）
_LIMIT = 1_000_000  # tsvector 最大 1MB，超出的词不收
_UPSERT = """INSERT INTO page_fts(page_id,tsv) VALUES(:p, CAST(:v AS tsvector)) ON CONFLICT(page_id) DO UPDATE SET tsv=excluded.tsv"""


def _quote(w: str) -> str:
    return "'" + w.replace("\\", "\\\\").replace("'", "''") + "'"


def _vector(workspace_id: str, title: str, body: str) -> str:
    pre, at, size, n = workspace_id[-8:], {}, 0, 0
    for weight, tokens in (("A", title), ("C", body)):
        for w in tokens.split():
            w, n = w[:MAX_WORD], n + 1
            seen = at.get(w)
            if seen is None:
                size += len(w.encode()) + 14
                if size > _LIMIT:
                    break
                at[w] = [f"{min(n, 16383)}{weight}"]
            elif len(seen) < 32:  # 出现次数只影响相关度，封顶即可
                size += 2
                seen.append(f"{min(n, 16383)}{weight}")
    return " ".join(f"{_quote(pre + w)}:{','.join(l)}" for w, l in at.items())


def index(db, workspace_id: str, page_id: str, title: str, body: str) -> None:
    t, b = search_tokens(title), search_tokens(body[:MAX_INDEX_CHARS])
    if config.IS_SQLITE:
        db.execute(text("DELETE FROM page_fts WHERE rowid IN (SELECT rowid FROM page_fts_map WHERE page_id=:p)"), {"p": page_id})
        rid = db.execute(text("INSERT INTO page_fts_map(page_id) VALUES(:p) ON CONFLICT(page_id) DO UPDATE SET page_id=excluded.page_id RETURNING rowid"), {"p": page_id}).scalar()
        db.execute(text("INSERT INTO page_fts(rowid,page_id,title,body) VALUES(:r,:p,:t,:b)"), {"r": rid, "p": page_id, "t": t, "b": b})
    else:
        db.execute(text(_UPSERT), {"p": page_id, "v": _vector(workspace_id, t, b)})


def index_new(db, workspace_id: str, docs: list[tuple[str, str, str]]) -> None:
    """整批收录刚插入的页面（导入用），调用方保证它们还没有索引。"""
    rows = [{"p": i, "t": search_tokens(t), "b": search_tokens(b[:MAX_INDEX_CHARS])} for i, t, b in docs]
    if config.IS_SQLITE:
        base = db.execute(text("SELECT coalesce(max(rowid),0) FROM page_fts_map")).scalar()
        for n, r in enumerate(rows, 1):
            r["r"] = base + n
        db.execute(text("INSERT INTO page_fts_map(rowid,page_id) VALUES(:r,:p)"), rows)
        db.execute(text("INSERT INTO page_fts(rowid,page_id,title,body) VALUES(:r,:p,:t,:b)"), rows)
    else:
        db.execute(text(_UPSERT), [{"p": r["p"], "v": _vector(workspace_id, r["t"], r["b"])} for r in rows])


def remove(db, ids: list[str]) -> None:
    if not config.IS_SQLITE:
        return  # 外键级联
    for part in chunks(ids):
        for q in ("DELETE FROM page_fts WHERE rowid IN (SELECT rowid FROM page_fts_map WHERE page_id IN :p)", "DELETE FROM page_fts_map WHERE page_id IN :p"):
            db.execute(text(q).bindparams(bindparam("p", expanding=True)), {"p": part})


def search(db, workspace_id: str, q: str, limit: int = 200, title_only: bool = False) -> list[tuple[str, float]]:
    """返回 [(page_id, 得分)]，得分越大越相关。"""
    terms = query_terms(q)
    if not terms:
        return []
    if config.IS_SQLITE:
        match = " AND ".join(f'"{w}"{"*" if prefix else ""}' for w, prefix in terms)
        if title_only:
            match = f"title:({match})"
        rows = db.execute(text("""SELECT f.page_id, -bm25(page_fts,0,10.0,1.0) AS s FROM page_fts f JOIN pages p ON p.id=f.page_id
                                  WHERE page_fts MATCH :m AND p.workspace_id=:w AND p.trashed_at IS NULL ORDER BY s DESC LIMIT :n"""),
                          {"m": match, "w": workspace_id, "n": limit}).all()
    else:
        pre = workspace_id[-8:]
        match = " & ".join(_quote(pre + w[:MAX_WORD]) + (":" + "*" * prefix + "A" * title_only if prefix or title_only else "") for w, prefix in terms)
        # 先按相关度截断再去核对页面，命中几千条时不必逐条查 pages；多取两倍给回收站里的留余量
        # 按主键逐条核对（OFFSET 0 不让条件下推）：刚导入大量条目、统计信息还没更新时，直接 JOIN 会反复扫整个工作区
        rows = db.execute(text("""WITH f AS MATERIALIZED (SELECT page_id, ts_rank(tsv, CAST(:m AS tsquery)) AS s FROM page_fts WHERE tsv @@ CAST(:m AS tsquery) ORDER BY s DESC LIMIT :n * 3)
                                  SELECT f.page_id, f.s FROM f, LATERAL (SELECT workspace_id, trashed_at FROM pages WHERE id=f.page_id OFFSET 0) p
                                  WHERE p.workspace_id=:w AND p.trashed_at IS NULL ORDER BY f.s DESC LIMIT :n"""),
                          {"m": match, "w": workspace_id, "n": limit}).all()
    return [(r[0], float(r[1])) for r in rows]
