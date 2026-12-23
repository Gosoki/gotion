"""MCP 服务（/mcp）：让 Claude Code 等 AI 助手直接读写工作区，用「API 令牌」登录。

每次请求各自独立、不留会话。新版协议（2026-07-28）把版本写在每个请求里；旧版先握手（initialize），两种都接。
"""
import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from .. import mcp_tools
from ..db import read_session
from ..errors import ApiError
from .public_api import token_auth

router = APIRouter(include_in_schema=False)
MODERN = ["2026-07-28"]
LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26"]
INFO = {"name": "gotion", "title": "Gotion", "version": "2.0"}
META = "io.modelcontextprotocol/"
MAX_BODY = 12 * 1024 * 1024


class RpcError(Exception):
    def __init__(self, status: int, code: int, message: str, data: dict | None = None):
        super().__init__(message)
        self.status, self.error = status, {"code": code, "message": message, **({"data": data} if data else {})}


def _reply(body: dict, status: int = 200) -> Response:
    return Response(json.dumps(body, ensure_ascii=False), status, media_type="application/json")


@router.api_route("/mcp", methods=["GET", "DELETE", "PUT", "PATCH"])
def not_allowed():
    return Response(status_code=405, headers={"Allow": "POST"})


@router.post("/mcp")
async def mcp(request: Request):
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):  # 别的网站不能借访问者的浏览器来连内网里的服务
        return _reply({"jsonrpc": "2.0", "error": {"code": -32600, "message": "Origin not allowed"}}, 403)
    size = request.headers.get("content-length", "")
    if size.isdigit() and int(size) > MAX_BODY:
        return _reply({"jsonrpc": "2.0", "error": {"code": -32600, "message": "Request too large"}}, 413)

    def login():
        with read_session() as db:
            return token_auth(db, request.headers.get("authorization", ""))
    try:
        token = await run_in_threadpool(login)
    except ApiError:
        return Response('{"error":"invalid_token"}', 401, {"WWW-Authenticate": 'Bearer error="invalid_token"'}, "application/json")
    rid = None
    try:
        try:
            msg = json.loads(await request.body())
        except ValueError:
            raise RpcError(400, -32700, "Parse error") from None
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str) or not isinstance(msg.get("params", {}), dict):
            raise RpcError(400, -32600, "Invalid request")
        rid = msg.get("id")
        if rid is None:
            return Response(status_code=202)  # 通知：旧版握手完会发一条，收下即可
        result = await run_in_threadpool(_handle, token, msg["method"], msg.get("params") or {}, request.headers)
        return _reply({"jsonrpc": "2.0", "id": rid, "result": result})
    except RpcError as e:
        return _reply({"jsonrpc": "2.0", **({"id": rid} if rid is not None else {}), "error": e.error}, e.status)


def _handle(token, method: str, params: dict, headers) -> dict:
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    ver, sent = meta.get(META + "protocolVersion"), headers.get("mcp-protocol-version")
    modern = ver is not None or sent in MODERN
    if modern:
        _check(method, params, meta, ver, headers)
    elif method != "initialize" and sent and sent not in LEGACY:
        raise RpcError(400, -32022, "Unsupported protocol version", {"supported": MODERN + LEGACY, "requested": sent})

    def done(extra: dict, ttl: int | None = None) -> dict:
        if not modern:
            return extra
        return {"_meta": {META + "serverInfo": INFO}, "resultType": "complete", **extra, **({"ttlMs": ttl, "cacheScope": "private"} if ttl is not None else {})}

    if method == "initialize" and not modern:
        want = params.get("protocolVersion")
        return {"protocolVersion": want if want in LEGACY else LEGACY[0], "capabilities": {"tools": {}}, "serverInfo": INFO, "instructions": mcp_tools.INSTRUCTIONS}
    if method == "ping" and not modern:
        return {}
    if method == "server/discover" and modern:
        return done({"supportedVersions": MODERN + LEGACY, "capabilities": {"tools": {}}, "instructions": mcp_tools.INSTRUCTIONS}, 3_600_000)
    if method == "tools/list":
        return done({"tools": mcp_tools.describe(token.readonly)}, 300_000)
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in mcp_tools.TOOLS or not isinstance(args, dict):
            raise RpcError(400 if modern else 200, -32602, f"Unknown tool: {name}")
        texts, failed = mcp_tools.call(token, name, args)
        return done({"content": [{"type": "text", "text": x} for x in texts], "isError": failed})
    raise RpcError(404 if modern else 200, -32601, "Method not found")


def _check(method: str, params: dict, meta: dict, ver, headers) -> None:
    """新版协议：请求头和正文里写的必须一致。"""
    for h, want in (("mcp-protocol-version", ver), ("mcp-method", method), *([("mcp-name", params.get("name"))] if method == "tools/call" else [])):
        if headers.get(h) != want:
            raise RpcError(400, -32020, f"Header mismatch: {h} header value {headers.get(h)!r} does not match body value {want!r}")
    if ver not in MODERN:
        raise RpcError(400, -32022, "Unsupported protocol version", {"supported": MODERN + LEGACY, "requested": ver})
    if not isinstance(meta.get(META + "clientCapabilities"), dict):
        raise RpcError(400, -32602, f"Missing _meta.{META}clientCapabilities")
