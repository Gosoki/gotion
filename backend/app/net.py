"""服务端对外请求的统一出口：防 SSRF（拒绝内网/环回/元数据地址，并把连接钉在校验过的 IP 上）。"""
import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

from .errors import bad

UA = "Mozilla/5.0 (compatible; GotionBot/1.0)"


def _resolve(host: str, port: int, allow_private: bool) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise bad("fetch_failed", "dns") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not allow_private and not ip.is_global:
            raise bad("fetch_blocked", "private address")
    return infos[0][4][0]


def fetch(method: str, url: str, *, total=20.0, **kw) -> tuple[str, httpx.Headers, bytes, int]:
    """返回 (最终 URL, 响应头, 正文前 max_bytes 字节, 状态码)。在工作线程里调用。

    total 是整个过程的总时限：对方可以每隔几秒吐一个字节，单次读取的超时拦不住。"""
    async def run():
        async with asyncio.timeout(total):
            return await _fetch(method, url, **kw)
    try:
        return asyncio.run(run())
    except TimeoutError as e:
        raise bad("fetch_failed", "timeout") from e


async def _fetch(method: str, url: str, *, allow_private=False, max_bytes=1_500_000, timeout=8.0, headers=None, json=None, max_redirects=4) -> tuple[str, httpx.Headers, bytes, int]:
    """每次跳转都重新校验目标地址。"""
    for _ in range(max_redirects + 1):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise bad("invalid_url")
        port = u.port or (443 if u.scheme == "https" else 80)
        ip = await asyncio.to_thread(_resolve, u.hostname, port, allow_private)
        host = f"[{ip}]" if ":" in ip else ip
        pinned = f"{u.scheme}://{host}:{port}{u.path or '/'}{'?' + u.query if u.query else ''}"
        hdrs = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7", **(headers or {}), "Host": u.netloc.rsplit("@", 1)[-1]}
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as c:
                async with c.stream(method, pinned, headers=hdrs, json=json, extensions={"sni_hostname": u.hostname}) as r:
                    if r.is_redirect and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    buf = bytearray()
                    async for part in r.aiter_bytes():
                        buf += part
                        if len(buf) >= max_bytes:
                            break
                    return url, r.headers, bytes(buf[:max_bytes]), r.status_code
        except httpx.HTTPError as e:
            raise bad("fetch_failed", type(e).__name__) from e
    raise bad("fetch_failed", "too many redirects")
