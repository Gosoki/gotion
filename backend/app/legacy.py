"""把旧版 gotion.db（纯表格时代）只读导入到新工作区。原文件不会被修改。"""
import json
import sqlite3

from sqlalchemy import select

from . import config
from .models import Teamspace
from .ops import Tx
from .util import new_id, pos_sequence
from .values import COLORS

# 旧版自由取色 → 新版固定色板（按色相就近），保证深浅色主题下都清晰
_RGB = {"gray": (144, 147, 153), "brown": (160, 110, 80), "orange": (230, 162, 60), "yellow": (240, 210, 90), "green": (103, 194, 58), "blue": (64, 158, 255), "purple": (179, 127, 235), "pink": (235, 110, 170), "red": (245, 108, 108)}
TYPES = {"text": "text", "number": "number", "select": "select", "tags": "multi_select", "url": "url", "table_ref": "page_ref"}


def available() -> bool:
    p = config.LEGACY_DB
    if not p.is_file():
        return False
    try:
        with sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True) as c:
            return c.execute("SELECT COUNT(*) FROM gotion_tables").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def _color(hex_: str | None, i: int) -> str:
    try:
        rgb = tuple(int(hex_.lstrip("#")[j:j + 2], 16) for j in (0, 2, 4))
        return min(_RGB, key=lambda k: sum((a - b) ** 2 for a, b in zip(_RGB[k], rgb)))
    except (ValueError, AttributeError, IndexError):
        return COLORS[i % len(COLORS)]


def import_into(db, ws_id: str, user_id: str, locale: str = "zh") -> int:
    with sqlite3.connect(f"file:{config.LEGACY_DB}?mode=ro&immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        tables = [dict(r) for r in c.execute("SELECT * FROM gotion_tables ORDER BY sort_order, id")]
        columns = [dict(r) for r in c.execute("SELECT * FROM gotion_columns ORDER BY sort_order, id")]
        rows = [dict(r) for r in c.execute("SELECT * FROM gotion_rows ORDER BY sort_order, id")]
    ts = db.scalars(select(Teamspace).where(Teamspace.workspace_id == ws_id)).first()
    ids = {t["id"]: new_id() for t in tables}
    tx = Tx(db, ws_id, user_id)
    tx.automated = True
    done: set[int] = set()

    def build(t: dict) -> None:
        parent = t["parent_id"] if t["parent_id"] in ids and t["parent_id"] != t["id"] else None
        cols = [x for x in columns if x["table_id"] == t["id"]]
        # 标题列：优先旧版标记的，否则取第一个文本列
        title = next((x for x in cols if x["is_title"] and x["type"] == "text"), None) or next((x for x in cols if x["type"] == "text"), None)
        props, conv, widths = [], {}, {}
        poss = pos_sequence(len(cols) + 1)
        if title is None:
            props.append({"id": "title", "name": {"zh": "名称", "ja": "名前"}.get(locale, "Name"), "type": "title", "position": poss[0]})
        for i, x in enumerate(cols):
            pid = "title" if x is title else new_id()[-12:]
            cfg = json.loads(x["config"] or "{}") if x["config"] else {}
            typ = "title" if x is title else TYPES.get(x["type"], "text")
            config_, by = {}, {}
            if typ in ("select", "multi_select"):
                opts = [{"id": new_id()[-12:], "name": o.get("label", ""), "color": _color(o.get("color"), j)} for j, o in enumerate(cfg.get("options") or []) if o.get("label")]
                by = {o["name"]: o["id"] for o in opts}
                config_ = {"options": opts}
            props.append({"id": pid, "name": x["name"], "type": typ, "config": config_, "position": poss[i + 1]})
            conv[x["key"]] = (pid, typ, by, config_)
            widths[pid] = max(60, x["width"] or 200)
        mine = [r for r in rows if r["table_id"] == t["id"]]
        parsed = [json.loads(r["data"] or "{}") for r in mine]
        # 单元格里出现过、但选项表里没有的值也补成选项，不丢数据
        for d in parsed:
            for k, (pid, typ, by, cfg) in conv.items():
                if typ in ("select", "multi_select"):
                    for v in (d.get(k) if isinstance(d.get(k), list) else [d.get(k)]):
                        if v and str(v) not in by:
                            o = {"id": new_id()[-12:], "name": str(v), "color": COLORS[len(by) % len(COLORS)]}
                            cfg["options"].append(o)
                            by[str(v)] = o["id"]
        place = {"parent_id": ids[parent]} if parent else {"teamspace_id": ts.id}
        tx.page_create({"id": ids[t["id"]], "kind": "database", "title": t["name"], "icon": t["icon"], **place, "properties": props,
                        "views": [{"name": {"zh": "表格", "ja": "テーブル"}.get(locale, "Table"), "type": "table", "config": {"widths": widths}}]})
        for d, pos in zip(parsed, pos_sequence(len(mine))):
            name, out = "", {}
            for k, (pid, typ, by, _) in conv.items():
                v = d.get(k)
                if v in (None, "", []):
                    continue
                if typ == "title":
                    name = str(v)
                elif typ == "select":
                    out[pid] = by[str(v[0] if isinstance(v, list) else v)]
                elif typ == "multi_select":
                    out[pid] = [by[str(x)] for x in (v if isinstance(v, list) else [v])]
                elif typ == "page_ref":
                    if int(v) in ids:
                        out[pid] = [ids[int(v)]]
                elif typ == "number":
                    out[pid] = v if isinstance(v, (int, float)) else None
                else:
                    out[pid] = str(v)
            tx.page_create({"id": new_id(), "db_id": ids[t["id"]], "title": name, "props": out, "position": pos})
        done.add(t["id"])

    pending = list(tables)
    while pending:  # 先建父表再建子表
        ready = [t for t in pending if t["parent_id"] not in ids or t["parent_id"] in done or t["parent_id"] == t["id"]] or pending[:1]
        for t in ready:
            build(t)
            pending.remove(t)
    tx.finish()
    return len(tables)
