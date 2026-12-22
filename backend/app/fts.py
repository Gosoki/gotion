"""全文搜索：SQLite 用 FTS5，PostgreSQL 用 tsvector。分词统一在 Python 侧做（见 util.search_tokens），中日文两字词也能精确命中。"""
from sqlalchemy import text

from . import config
from .util import query_terms, search_tokens

MAX_INDEX_CHARS = 400_000


def index(db, page_id: str, title: str, body: str) -> None:
    t, b = search_tokens(title), search_tokens(body[:MAX_INDEX_CHARS])
    if config.IS_SQLITE:
        db.execute(text("DELETE FROM page_fts WHERE rowid IN (SELECT rowid FROM page_fts_map WHERE page_id=:p)"), {"p": page_id})
        rid = db.execute(text("INSERT INTO page_fts_map(page_id) VALUES(:p) ON CONFLICT(page_id) DO UPDATE SET page_id=excluded.page_id RETURNING rowid"), {"p": page_id}).scalar()
        db.execute(text("INSERT INTO page_fts(rowid,page_id,title,body) VALUES(:r,:p,:t,:b)"), {"r": rid, "p": page_id, "t": t, "b": b})
    else:
        db.execute(text("""INSERT INTO page_fts(page_id,tsv) VALUES(:p, setweight(to_tsvector('simple',:t),'A')||setweight(to_tsvector('simple',:b),'C'))
                           ON CONFLICT(page_id) DO UPDATE SET tsv=excluded.tsv"""), {"p": page_id, "t": t[:200_000], "b": b[:800_000]})


def index_new(db, docs: list[tuple[str, str, str]]) -> None:
    """整批收录刚插入的页面（导入用），调用方保证它们还没有索引。"""
    rows = [{"p": i, "t": search_tokens(t), "b": search_tokens(b[:MAX_INDEX_CHARS])} for i, t, b in docs]
    if config.IS_SQLITE:
        base = db.execute(text("SELECT coalesce(max(rowid),0) FROM page_fts_map")).scalar()
        for n, r in enumerate(rows, 1):
            r["r"] = base + n
        db.execute(text("INSERT INTO page_fts_map(rowid,page_id) VALUES(:r,:p)"), rows)
        db.execute(text("INSERT INTO page_fts(rowid,page_id,title,body) VALUES(:r,:p,:t,:b)"), rows)
    else:
        db.execute(text("INSERT INTO page_fts(page_id,tsv) VALUES(:p, setweight(to_tsvector('simple',:t),'A')||setweight(to_tsvector('simple',:b),'C'))"), rows)


def remove(db, ids: list[str]) -> None:
    if not config.IS_SQLITE:
        return  # 外键级联
    for i in ids:
        db.execute(text("DELETE FROM page_fts WHERE rowid IN (SELECT rowid FROM page_fts_map WHERE page_id=:p)"), {"p": i})
        db.execute(text("DELETE FROM page_fts_map WHERE page_id=:p"), {"p": i})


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
        weight = "A" if title_only else ""
        parts = []
        for w, prefix in terms:
            suffix = ("*" if prefix else "") + weight
            parts.append("'" + w.replace("'", "''").replace("\\", "") + "'" + (f":{suffix}" if suffix else ""))
        rows = db.execute(text("""SELECT f.page_id, ts_rank(f.tsv, to_tsquery('simple',:m)) AS s FROM page_fts f JOIN pages p ON p.id=f.page_id
                                  WHERE f.tsv @@ to_tsquery('simple',:m) AND p.workspace_id=:w AND p.trashed_at IS NULL ORDER BY s DESC LIMIT :n"""),
                          {"m": " & ".join(parts), "w": workspace_id, "n": limit}).all()
    return [(r[0], float(r[1])) for r in rows]
