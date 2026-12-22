"""通行密钥与单点登录。用软件模拟的认证器和身份服务走完整流程。"""
import hashlib
import json
import struct
import time
from urllib.parse import parse_qs, urlsplit

import cbor2
import httpx
import jwt
import pytest
from conftest import User
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient
from webauthn.helpers import bytes_to_base64url as b64

from app import oidc, security
from app.db import write_session
from app.models import User as Row
from app.util import new_id
from main import app

SITE = {"Origin": "http://testserver"}
HTTP = httpx.Client


class Authenticator:
    def __init__(self):
        self.key, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), new_id().encode(), 0

    def _data(self, flags: int, extra=b"") -> bytes:
        self.count += 1
        return hashlib.sha256(b"testserver").digest() + bytes([flags]) + struct.pack(">I", self.count) + extra

    @staticmethod
    def _client(kind: str, challenge: str, origin: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}).encode()

    def create(self, o: dict, origin=SITE["Origin"]) -> dict:
        n = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        auth = self._data(0x45, bytes(16) + struct.pack(">H", len(self.id)) + self.id + cose)
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": b64(self._client("webauthn.create", o["challenge"], origin)), "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth}))}}

    def get(self, o: dict, origin=SITE["Origin"], flags=0x05) -> dict:
        auth, client = self._data(flags), self._client("webauthn.get", o["challenge"], origin)
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {"clientDataJSON": b64(client), "authenticatorData": b64(auth), "signature": b64(sig), "userHandle": None}}


def guest() -> TestClient:
    return TestClient(app, headers={"X-Gotion": "1", **SITE})


def add_key(u: User, password="password-123") -> tuple[Authenticator, dict]:
    a = Authenticator()
    r = u.req("POST", "/me/passkeys/options", json={"password": password}, headers=SITE)
    return a, u.req("POST", "/me/passkeys", json={"flow": r["flow"], "credential": a.create(r["options"]), "name": "电脑"}, headers=SITE)


def sign_in(a: Authenticator, **kw):
    g = guest()
    r = g.post("/api/auth/passkey/options").json()
    body = {"flow": r["flow"], "credential": a.get(r["options"], **kw)}
    return g, body, g.post("/api/auth/passkey", json=body)


def test_passkey():
    u = User("pk1")
    assert u.req("POST", "/me/passkeys/options", 400, json={"password": "wrong"}, headers=SITE)["code"] == "wrong_password"
    a, p = add_key(u)
    assert [x["name"] for x in u.get("/me/passkeys")] == ["电脑"]
    g, body, r = sign_in(a)
    assert r.status_code == 200 and r.json()["user"]["id"] == u.id
    assert g.get("/api/boot").json()["user"]["id"] == u.id
    assert guest().post("/api/auth/passkey", json=body).status_code == 400  # 同一次挑战不能重放
    assert sign_in(a, origin="http://evil.example")[2].json()["code"] == "passkey_failed"  # 仿冒网站转发
    assert sign_in(a, flags=0x01)[2].status_code == 401  # 没验指纹或 PIN
    assert sign_in(Authenticator())[2].json()["code"] == "passkey_unknown"
    other = User("pk2")
    other.req("DELETE", f"/me/passkeys/{p['id']}", 404)
    u.req("DELETE", f"/me/passkeys/{p['id']}")
    assert sign_in(a)[2].status_code == 401


def test_reset_drops_passkeys():
    u = User("pk3")
    a, _ = add_key(u)
    with write_session() as db:
        token = security.new_reset(db, u.id)
    assert guest().post("/api/auth/reset", json={"token": token, "password": "another-pass-1"}).status_code == 200
    assert sign_in(a)[2].status_code == 401


# ── 单点登录 ─────────────────────────────────────────────
class Idp:
    url = "https://id.example.com"

    def __init__(self):
        self.key, self.claims, self.over = rsa.generate_private_key(65537, 2048), {}, {}

    def handle(self, r: httpx.Request) -> httpx.Response:
        path = r.url.path
        if path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": self.url, "authorization_endpoint": self.url + "/auth", "token_endpoint": self.url + "/token", "jwks_uri": self.url + "/keys"})
        if path == "/keys":
            k = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
            return httpx.Response(200, json={"keys": [{**k, "kid": "k1", "use": "sig"}]})
        form = {k: v[0] for k, v in parse_qs(r.content.decode()).items()}
        assert b64(hashlib.sha256(form["code_verifier"].encode()).digest()) == self.asked["code_challenge"]
        t = int(time.time())
        body = {"iss": self.url, "aud": "gotion", "iat": t, "exp": t + 60, "nonce": self.asked["nonce"], **self.claims, **self.over}
        return httpx.Response(200, json={"id_token": jwt.encode(body, self.signer if hasattr(self, "signer") else self.key, "RS256", headers={"kid": "k1"}), "access_token": "x"})

    def visit(self, c: TestClient, start: str) -> str:
        """走一遍跳转，返回最后落到的地址。"""
        self.asked = {k: v[0] for k, v in parse_qs(urlsplit(start).query).items()}
        return c.get("/api/auth/oidc/callback", params={"code": "c", "state": self.asked["state"]}, follow_redirects=False).headers["location"]

    def login(self, c: TestClient | None = None, **q) -> tuple[TestClient, str]:
        c = c or guest()
        return c, self.visit(c, c.get("/api/auth/oidc/start", params=q, follow_redirects=False).headers["location"])


@pytest.fixture
def idp(monkeypatch):
    x = Idp()
    monkeypatch.setattr(oidc, "_http", lambda: HTTP(transport=httpx.MockTransport(x.handle)))
    admin = User("sso-admin")
    with write_session() as db:
        db.get(Row, admin.id).is_admin = True
    admin.req("PATCH", "/admin/settings", json={"oidc_issuer": x.url, "oidc_client_id": "gotion", "oidc_client_secret": "s3", "oidc_name": "公司账号"})
    x.admin = admin
    yield x
    admin.req("PATCH", "/admin/settings", json={"oidc_issuer": "", "oidc_client_id": "", "oidc_client_secret": "", "oidc_signup": True, "oidc_trust_email": False, "allow_signup": True})


def wipe(*emails):
    from sqlalchemy import delete
    with write_session() as db:
        db.execute(delete(Row).where(Row.email.in_(emails)))


@pytest.fixture(autouse=True)
def clean():
    yield
    wipe("sso-admin@example.com", "neo@corp.com", "sso1@example.com")


def test_sso_signup_and_return(idp):
    assert guest().get("/api/boot").json()["sso"] == "公司账号"
    assert idp.admin.get("/admin/settings")["values"]["oidc_client_secret"] == "••••••••"
    idp.claims = {"sub": "1", "email": "Neo@corp.com", "name": "Neo"}
    assert "oidc_email_unverified" in idp.login()[1]
    idp.claims["email_verified"] = True
    c, to = idp.login(next="/p/abc")
    me = c.get("/api/boot").json()["user"]
    assert to == "/p/abc" and me["email"] == "neo@corp.com" and me["has_password"] is False
    idp.claims = {"sub": "1", "email": "renamed@corp.com"}  # 以固定编号认人，换邮箱不影响
    assert idp.login()[0].get("/api/boot").json()["user"]["id"] == me["id"]
    assert idp.login(next="//evil.example")[1] == "/"
    # 没有密码的账号不能用任何密码登录，包括程序内置的占位密码
    for pw in ("", "gotion-dummy-password"):
        assert guest().post("/api/auth/login", json={"email": "neo@corp.com", "password": pw}).status_code == 401
    # 唯一的登录方式不许删；刚登录时可以直接设密码，之后就能删了
    iid = c.get("/api/me/identities").json()[0]["id"]
    assert c.delete(f"/api/me/identities/{iid}").json()["code"] == "last_login_method"
    assert c.post("/api/me/password", json={"new": "fresh-pass-1"}).status_code == 200
    assert c.delete(f"/api/me/identities/{iid}").status_code == 200


def test_sso_never_merges_silently(idp):
    u = User("sso1")
    idp.claims = {"sub": "9", "email": "sso1@example.com", "email_verified": True}
    c, to = idp.login()
    assert "oidc_link_required" in to and c.get("/api/boot").json()["user"] is None
    assert u.req("POST", "/me/identities", 400, json={"password": "no"})["code"] == "wrong_password"
    url = u.req("POST", "/me/identities", json={"password": "password-123"})["url"]
    assert idp.visit(u.http, url) == "/?settings=account"
    assert idp.login()[0].get("/api/boot").json()["user"]["id"] == u.id


@pytest.mark.parametrize("over", [{"nonce": "x"}, {"aud": "other"}, {"iss": "https://evil"}, {"exp": 1}])
def test_sso_rejects_bad_token(idp, over):
    idp.claims, idp.over = {"sub": "5", "email": "neo@corp.com", "email_verified": True}, over
    c, to = idp.login()
    assert "oidc_failed" in to and c.get("/api/boot").json()["user"] is None


def test_sso_rejects_forged_signature_and_foreign_callback(idp):
    idp.claims = {"sub": "5", "email": "neo@corp.com", "email_verified": True}
    c = guest()
    start = c.get("/api/auth/oidc/start", follow_redirects=False).headers["location"]
    assert "oidc_expired" in idp.visit(guest(), start)  # 别人的浏览器拿到回调链接也没用
    idp.signer = rsa.generate_private_key(65537, 2048)
    assert "oidc_failed" in idp.login()[1]


def test_sso_respects_signup_rules(idp):
    idp.admin.req("PATCH", "/admin/settings", json={"oidc_signup": False, "allow_signup": False})
    idp.claims = {"sub": "7", "email": "neo@corp.com", "email_verified": True}
    assert "signup_closed" in idp.login()[1]
