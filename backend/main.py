"""Gotion 后端入口。开发：python main.py；生产：同一进程同时提供 API、WebSocket 与前端静态文件。"""
import asyncio
import base64
import hashlib
import logging
import re
import sys
import threading
from contextlib import asynccontextmanager
from html import escape

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeout
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware

from app import config, events, jobs, migrate, security, settings
from app.db import read_session, unavailable, write_session
from app.errors import ApiError
from app.models import ApiToken, Page, PageText, Publish, User
from app.perms import VIEW, Access
from app.realtime import hub
from app.routers import admin, agenda, ai, auth, comments, databases, exchange, feeds, files, geo, inbox, mcp, pages, public_api, search, signin, workspaces
from app.util import whole

# 正文引擎删除节点时是递归的，线程默认的栈（macOS 只有 512 KB）遇到嵌套很深的正文会让整个进程崩掉。只占地址空间，用到才真占内存
threading.stack_size(64 << 20)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("gotion")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await run_in_threadpool(migrate.upgrade)
    await hub.start()
    await run_in_threadpool(events.start)
    task = asyncio.create_task(jobs.loop())
    yield
    task.cancel()
    await hub.stop()


app = FastAPI(title="Gotion API", version="2.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1500, compresslevel=3)


HEADERS = ((b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"strict-origin-when-cross-origin"))


BODY_ANON, BODY_USER = 1 << 20, 64 << 20  # 上传文件之外的请求最多收多少字节：没登录的 / 登录的。安全上限，不是可调的规则


async def read_body(scope, receive):
    """把请求体收齐再往下交，超过上限就不收了（返回 None）。JSON 里的半个表情顺便换掉：数据库和正文引擎都不收，这次修改会永远存不上。"""
    headers, parts, size, cap = dict(scope["headers"]), [], 0, BODY_ANON
    while True:
        m = await receive()
        if m["type"] != "http.request":
            return receive  # 对方断开了
        parts.append(m.get("body", b""))
        size += len(parts[-1])
        if size > cap:
            if cap == BODY_USER or not await run_in_threadpool(known, Request(scope)):
                return None
            cap = BODY_USER
            if size > cap:
                return None
        if not m.get("more_body"):
            break
    body, sent = b"".join(parts), False
    if b"json" in headers.get(b"content-type", b"").lower():
        body = await run_in_threadpool(whole, body) if size > BODY_ANON else whole(body)  # 前后一样长，Content-Length 不用改

    async def read():
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}
    return read


def known(request: Request) -> bool:
    """登录了，或带着有效的 API 令牌。"""
    with read_session() as db:
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        return bool(security.user_from_token(db, request.cookies.get(security.COOKIE)) or token and db.scalar(select(ApiToken.id).where(ApiToken.token_hash == security.sha(token))))


class Guard:
    """入口检查与统一响应头。直接写成 ASGI：框架自带的装饰器写法会给每个请求多开一个任务和两条内存管道。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        api = scope["path"].startswith("/api/")

        async def out(m):
            if m["type"] == "http.response.start":
                names = {k.lower() for k, _ in m["headers"]}
                m["headers"] = [*m["headers"], *(h for h in HEADERS if h[0] not in names), *([(b"cache-control", b"no-store")] if api and b"cache-control" not in names else [])]
            await send(m)
        denied = await deny(Request(scope))
        if not denied and scope["method"] in ("POST", "PUT", "PATCH", "DELETE") and not dict(scope["headers"]).get(b"content-type", b"").lower().startswith(b"multipart/"):
            receive = await read_body(scope, receive)
            denied = None if receive else JSONResponse({"code": "too_large"}, 413)
        await (denied or self.app)(scope, receive, out)


app.add_middleware(Guard)


async def deny(request: Request) -> JSONResponse | None:
    path = request.url.path
    # CSRF：跨站表单/脚本无法带自定义头；公开 API 用 Bearer 令牌，不依赖 cookie
    if request.method not in ("GET", "HEAD", "OPTIONS") and path.startswith("/api/") and not path.startswith(("/api/v1/", "/api/hooks/")) and request.headers.get("x-gotion") != "1":
        return JSONResponse({"code": "csrf"}, 403)
    if request.headers.get("content-type", "").lower().startswith("multipart/"):
        # 框架会先把整个请求体收完才轮到接口验身份，所以上传在这里就要挡：没登录的、超过上限的都不收
        def limit() -> int | None:
            with read_session() as db:
                return settings.get(db, "max_upload_mb") if security.user_from_token(db, request.cookies.get(security.COOKIE)) else None
        mb = await run_in_threadpool(limit)
        if mb is None:
            return JSONResponse({"code": "unauthorized"}, 401)
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > (mb + 1) * 1048576:
            return JSONResponse({"code": "file_too_large", "max_mb": mb}, 413)
    return None


@app.exception_handler(ApiError)
async def on_api_error(_: Request, e: ApiError):
    return JSONResponse({"code": e.code, "detail": e.detail, **e.extra}, e.status)


@app.exception_handler(DBAPIError)
@app.exception_handler(PoolTimeout)
async def on_db_error(_: Request, e: DBAPIError | PoolTimeout):
    if not unavailable(e):
        raise e
    log.warning("数据库暂时不可用：%s", str(getattr(e, "orig", e)).strip().split("\n")[0])
    return JSONResponse({"code": "network"}, 503, {"Retry-After": "2"})  # 前端收到 503 会留着改动等恢复


@app.exception_handler(RequestValidationError)
async def on_validation(_: Request, e: RequestValidationError):
    first = e.errors()[0] if e.errors() else {}
    return JSONResponse({"code": "invalid_value", "detail": f"{'.'.join(map(str, first.get('loc', ())))}: {first.get('msg', '')}"}, 422)


for r in (auth, signin, workspaces, pages, databases, feeds, agenda, comments, search, geo, ai, files, inbox, exchange, admin, public_api, mcp):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    with read_session() as db:
        db.connection()
    return {"status": "ok"}


@app.websocket("/api/ws")
async def ws(socket: WebSocket, workspace: str, client: str = ""):
    # 浏览器的 WebSocket 不受同源策略限制，必须自己校验来源
    origin, host = socket.headers.get("origin"), socket.headers.get("host")
    if origin and origin.split("://", 1)[-1] != host:
        await socket.close(4403)
        return

    def check():
        with read_session() as db:
            hit = security.user_from_token(db, socket.cookies.get(security.COOKIE))
            return (hit[0].id, hit[1].id) if hit and Access(db, hit[0].id).member_role(workspace) else None
    who = await run_in_threadpool(check)
    await socket.accept()
    if who is None:
        await socket.close(4401)
        return
    await hub.handle(socket, *who, workspace, client[:64])


# 代码块里的 HTML 预览：放进独立来源的沙箱页，脚本能跑，但读不到 Cookie、也碰不到外面的页面
SANDBOX = """<!doctype html><meta charset="utf-8"><script>
addEventListener("message", (e) => {
  document.open()
  document.write(e.data + "<script>new ResizeObserver(() => parent.postMessage({ gotionHeight: Math.ceil(document.documentElement.getBoundingClientRect().height) }, '*')).observe(document.documentElement)<\\/script>")
  document.close()
}, { once: true })
parent.postMessage({ gotionReady: true }, "*")
</script>"""


@app.get("/api/sandbox", include_in_schema=False)
def sandbox():
    return HTMLResponse(SANDBOX, headers={"Cache-Control": "public, max-age=3600", "X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-popups allow-modals; frame-ancestors 'self'"})


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def api_404(path: str):
    raise ApiError(404, "not_found", path)


# ── 前端静态文件（生产模式）──────────────────────────────
# 脚本只允许本站：即使将来某处漏过了富文本过滤，注入的脚本也跑不起来。图片/媒体/内嵌网页来自用户内容，放开。
# index.html 里防止深色模式闪白的那段内联脚本，用内容哈希单独放行。
CSP = ("default-src 'self'; script-src 'self'{inline}; style-src 'self' 'unsafe-inline'; img-src * data: blob:; media-src * blob:; frame-src *; font-src 'self' data:; "
       "connect-src 'self' ws: wss:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'")


def _index(meta: str = "", title: str = "") -> HTMLResponse:
    f = config.WEB_DIST / "index.html"
    if not f.exists():
        return HTMLResponse("<p>前端尚未构建：在 webside 目录执行 npm run build，或使用开发服务器。</p>", 503)
    html = f.read_text("utf-8")
    inline = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(m.encode()).digest()).decode()}'" for m in re.findall(r"<script>(.*?)</script>", html, re.S))
    if title:
        html = html.replace("<title>Gotion</title>", f"<title>{escape(title)}</title>")
    return HTMLResponse(html.replace("</head>", meta + "</head>", 1), headers={"Cache-Control": "no-cache", "X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": CSP.format(inline=inline)})


@app.get("/s/{slug}", include_in_schema=False)
def published(slug: str):
    """公开页面：把标题和摘要写进 HTML，搜索引擎与聊天软件的链接卡片才能识别。"""
    with read_session() as db:
        from sqlalchemy import select
        pub = db.scalars(select(Publish).where(Publish.slug == slug.lower())).first()
        a = Access(db, None)
        if pub is None or a.role(pub.page_id) < VIEW or a.trashed(pub.page_id):
            return _index('<meta name="robots" content="noindex">')
        p, tx = db.get(Page, pub.page_id), db.get(PageText, pub.page_id)
        desc = escape((tx.text if tx else "")[:180].replace("\n", " "), quote=True)
        title = p.title or "Untitled"
        meta = f'<meta name="description" content="{desc}"><meta property="og:title" content="{escape(title, quote=True)}"><meta property="og:description" content="{desc}"><meta property="og:type" content="article">'
        if not pub.indexable:
            meta += '<meta name="robots" content="noindex">'
        return _index(meta, title)


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path:
        f = (config.WEB_DIST / path).resolve()
        if f.is_relative_to(config.WEB_DIST.resolve()) and f.is_file():
            immutable = path.startswith("assets/")
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"})
        if path.startswith("assets/"):
            return JSONResponse({"code": "not_found"}, 404)
    return _index()


def reset_link(email: str) -> str:
    """所有管理员都进不去时的退路：python main.py reset 邮箱"""
    with write_session() as db:
        u = db.scalars(select(User).where(User.email == email.strip().lower())).first()
        return f"/reset/{security.new_reset(db, u.id)}" if u else ""


if __name__ == "__main__":
    if sys.argv[1:2] == ["reset"]:
        path = reset_link(" ".join(sys.argv[2:]))
        print(f"在浏览器打开「你的网址」加上这段路径，24 小时内有效：\n{path}" if path else "没有这个邮箱的账号")
        sys.exit(not path)
    if sys.argv[1:2] == ["restore"]:
        from pathlib import Path

        from app import backup
        if len(sys.argv) < 3:
            print("用法：python main.py restore 备份文件\n" + ("\n".join(str(backup.BACKUP_DIR / x["name"]) for x in backup.entries()) or "还没有备份"))
            sys.exit(1)
        msg = backup.restore(Path(" ".join(sys.argv[2:])))
        print(msg)
        sys.exit(not msg.startswith("已恢复"))
    import uvicorn
    uvicorn.run("main:app" if config.WORKERS > 1 else app, workers=config.WORKERS, host=config.HOST, port=config.PORT, proxy_headers=True, timeout_keep_alive=75, ws_max_size=32 * 1024 * 1024)
