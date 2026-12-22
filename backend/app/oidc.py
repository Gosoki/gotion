"""单点登录（OpenID Connect 授权码流程 + PKCE）。身份服务由管理员在面板里填写。"""
import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx
import jwt

from . import settings
from .errors import bad

ALGS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]  # 只收非对称签名


def config(db) -> dict:
    return {k: settings.get(db, f"oidc_{k}") for k in ("issuer", "client_id", "client_secret", "signup", "trust_email")}


def enabled(db) -> bool:
    return bool(settings.get(db, "oidc_issuer") and settings.get(db, "oidc_client_id"))


def _json(r: httpx.Response) -> dict:
    try:
        out = r.json()
    except ValueError:
        out = None
    if r.status_code != 200 or not isinstance(out, dict):
        why = f"{out['error']}: {out.get('error_description', '')}" if isinstance(out, dict) and out.get("error") else str(r.status_code)
        raise bad("oidc_failed", why[:300])
    return out


def _http() -> httpx.Client:
    return httpx.Client(timeout=10, trust_env=False)


def discover(http: httpx.Client, c: dict) -> dict:
    meta = _json(http.get(c["issuer"].rstrip("/") + "/.well-known/openid-configuration"))
    # 声明的地址必须就是管理员填的那个，否则可能连到了别人的身份服务
    if str(meta.get("issuer", "")).rstrip("/") != c["issuer"].rstrip("/"):
        raise bad("oidc_failed", f"issuer mismatch: {meta.get('issuer')}"[:300])
    if not all(isinstance(meta.get(k), str) for k in ("authorization_endpoint", "token_endpoint", "jwks_uri")):
        raise bad("oidc_failed", "incomplete discovery document")
    return meta


def start(c: dict, redirect_uri: str, state: str) -> tuple[str, dict]:
    """返回 (跳转网址, 回来时要核对的数据)。"""
    verifier, nonce = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    try:
        with _http() as http:
            meta = discover(http, c)
    except httpx.HTTPError as e:
        raise bad("oidc_failed", type(e).__name__) from e
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = urlencode({"response_type": "code", "client_id": c["client_id"], "redirect_uri": redirect_uri, "scope": "openid email profile", "state": state, "nonce": nonce,
                   "code_challenge": challenge, "code_challenge_method": "S256"})
    url = meta["authorization_endpoint"]
    return f"{url}{'&' if '?' in url else '?'}{q}", {"verifier": verifier, "nonce": nonce, "redirect_uri": redirect_uri}


def finish(c: dict, code: str, keep: dict) -> dict:
    """用授权码换身份信息并核对签名。返回 {sub, email, verified, name}。"""
    try:
        with _http() as http:
            meta = discover(http, c)
            form = {"grant_type": "authorization_code", "code": code, "redirect_uri": keep["redirect_uri"], "code_verifier": keep["verifier"], "client_id": c["client_id"]}
            auth = None
            if c["client_secret"]:
                if "client_secret_post" in (meta.get("token_endpoint_auth_methods_supported") or []):
                    form["client_secret"] = c["client_secret"]
                else:
                    auth = httpx.BasicAuth(c["client_id"], c["client_secret"])
            tok = _json(http.post(meta["token_endpoint"], data=form, auth=auth))
            claims = _verify(tok.get("id_token"), _json(http.get(meta["jwks_uri"])), c, meta["issuer"], keep["nonce"])
            if not claims.get("email") and meta.get("userinfo_endpoint") and tok.get("access_token"):
                more = _json(http.get(meta["userinfo_endpoint"], headers={"Authorization": f"Bearer {tok['access_token']}"}))
                if more.get("sub") == claims["sub"]:
                    claims = {**more, **claims}
    except httpx.HTTPError as e:
        raise bad("oidc_failed", type(e).__name__) from e
    email = str(claims.get("email") or "").strip().lower()
    return {"sub": str(claims["sub"]), "email": email, "verified": claims.get("email_verified") in (True, "true") or c["trust_email"],
            "name": str(claims.get("name") or claims.get("preferred_username") or email.split("@")[0]).strip()[:100]}


def _verify(token, jwks: dict, c: dict, issuer: str, nonce: str) -> dict:
    try:
        head = jwt.get_unverified_header(token)
        keys = [k for k in jwt.PyJWKSet.from_dict(jwks).keys if k.public_key_use in (None, "sig") and (not head.get("kid") or k.key_id == head["kid"])]
        if not keys:
            raise bad("oidc_failed", "no matching key")
        claims = jwt.decode(token, keys[0], algorithms=ALGS, audience=c["client_id"], issuer=issuer, leeway=60, options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except (jwt.PyJWTError, TypeError) as e:
        raise bad("oidc_failed", f"{type(e).__name__}: {e}"[:300]) from e
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise bad("oidc_failed", "nonce mismatch")
    return claims
