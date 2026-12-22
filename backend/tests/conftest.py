"""测试环境：默认 SQLite；GOTION_TEST_PG=1 时用内嵌 PostgreSQL 跑同一套用例。"""
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="gotion-test-"))
os.environ["GOTION_DATA_DIR"] = str(TMP / "data")
os.environ["GOTION_LEGACY_DB"] = str(TMP / "legacy.db")
if os.environ.get("GOTION_TEST_PG"):
    import pgserver
    _pg = pgserver.get_server(TMP / "pg")
    os.environ["GOTION_DATABASE_URL"] = _pg.get_uri()
else:
    os.environ.pop("GOTION_DATABASE_URL", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

with sqlite3.connect(TMP / "legacy.db") as c:
    c.executescript("""
    CREATE TABLE gotion_tables(id INTEGER PRIMARY KEY,name TEXT,icon TEXT,description TEXT,parent_id INTEGER,sort_order INTEGER);
    CREATE TABLE gotion_columns(id INTEGER PRIMARY KEY,table_id INTEGER,name TEXT,key TEXT,type TEXT,config TEXT,sort_order INTEGER,is_title INTEGER,width INTEGER);
    CREATE TABLE gotion_rows(id INTEGER PRIMARY KEY,table_id INTEGER,data TEXT,sort_order INTEGER);
    INSERT INTO gotion_tables VALUES(1,'角色','🌟',NULL,2,0),(2,'游戏','🎮',NULL,NULL,0);
    INSERT INTO gotion_columns VALUES(1,1,'标签','tags','tags','{"options":[{"label":"主角","color":"#409eff"}]}',0,0,120),(2,1,'日语名','ja','text',NULL,1,1,200),(3,2,'名','n','text',NULL,0,0,100),(4,2,'表','ref','table_ref',NULL,1,0,100);
    """)
    c.execute("INSERT INTO gotion_rows VALUES(1,1,?,0)", (json.dumps({"ja": "トラベラー", "tags": ["主角", "五星"], "已删列": 1}),))
    c.execute("INSERT INTO gotion_rows VALUES(2,2,?,0)", (json.dumps({"n": "原神", "ref": 1}),))

from sqlalchemy import delete  # noqa: E402

from app.db import write_session  # noqa: E402
from app.models import Throttle  # noqa: E402
from app.util import new_id  # noqa: E402
from main import app  # noqa: E402


_main = TestClient(app)


class User:
    """一个已登录用户的 HTTP 客户端。"""

    def __init__(self, name: str, **reg):
        self.http = TestClient(app, headers={"X-Gotion": "1"})
        self.http.portal = _main.portal  # 所有客户端共用服务端的事件循环，WebSocket 才能互相投递
        with write_session() as db:  # 同一个 IP 一小时只能注册有限次
            db.execute(delete(Throttle))
        r = self.http.post("/api/auth/register", json={"email": f"{name}@example.com", "name": name, "password": "password-123", **reg})
        assert r.status_code == 200, r.text
        self.id, self.ws = r.json()["user"]["id"], r.json()["workspace_id"]

    def req(self, method, path, expect=200, **kw):
        r = self.http.request(method, "/api" + path, **kw)
        assert r.status_code == expect, f"{method} {path} -> {r.status_code} {r.text}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def get(self, p, expect=200, **kw):
        return self.req("GET", p, expect, **kw)

    def tx(self, *ops, expect=200, ws=None):
        return self.req("POST", "/tx", expect, json={"workspace_id": ws or self.ws, "ops": list(ops)})

    def page(self, title="页", **kw):
        pid = new_id()
        self.tx({"op": "page.create", "id": pid, "title": title, **kw})
        return pid

    def database(self, title="库", properties=(), **kw):
        return self.page(title, kind="database", properties=[{"id": "title", "name": "名称", "type": "title"}, *properties], **kw)

    def boot(self, ws=None):
        return self.get(f"/workspaces/{ws or self.ws}/boot")

    def invite(self, name, role="member", **kw) -> "User":
        inv = self.req("POST", f"/workspaces/{self.ws}/invites", json={"role": role, **kw})
        u = User(name, invite=inv["token"])
        assert u.ws == self.ws
        return u


@pytest.fixture(scope="session", autouse=True)
def server():
    with _main:
        yield


@pytest.fixture(scope="session")
def owner(server):
    return User("owner")


@pytest.fixture(scope="session")
def member(owner):
    return owner.invite("member")


@pytest.fixture(scope="session")
def outsider(server, owner):
    return User("outsider")
