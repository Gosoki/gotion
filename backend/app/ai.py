"""可选的 AI：只负责把请求转给管理员配置的模型服务（OpenAI 兼容接口，如本机的 Ollama、LM Studio），默认关闭。"""
import asyncio
import json
import re
from collections.abc import AsyncIterator

import httpx

from . import settings

TOTAL = 600  # 一次回答最长时间（秒）
THINK = ("<think>", "</think>")


def config(db) -> dict:
    return {k: settings.get(db, f"ai_{k}") for k in ("url", "model", "key", "prompt", "max_tokens", "context_chars")}


def enabled(db) -> bool:
    return bool(settings.get(db, "ai_url") and settings.get(db, "ai_model"))


def _client(c: dict) -> httpx.AsyncClient:
    head = {"Authorization": f"Bearer {c['key']}"} if c["key"] else {}
    return httpx.AsyncClient(timeout=httpx.Timeout(120, connect=8), trust_env=False, headers=head)


def _reason(status: int, body: bytes) -> str:
    try:
        e = json.loads(body).get("error")
        return f"{status} {e.get('message') if isinstance(e, dict) else e}"[:300]
    except (ValueError, AttributeError):
        return str(status)


class _Visible:
    """去掉思考过程：有的模型把它写在 <think> 里，和回答混在一起。标签可能被拆成几段送来。"""

    def __init__(self):
        self.buf, self.inside, self.started = "", False, False

    def feed(self, s: str, last=False) -> str:
        self.buf += s
        out = ""
        while True:
            tag = THINK[self.inside]
            i = self.buf.find(tag)
            if i >= 0:
                out += "" if self.inside else self.buf[:i]
                self.buf, self.inside = self.buf[i + len(tag):], not self.inside
                continue
            keep = 0 if last else next((n for n in range(min(len(tag) - 1, len(self.buf)), 0, -1) if self.buf.endswith(tag[:n])), 0)
            cut = len(self.buf) - keep
            out += "" if self.inside else self.buf[:cut]
            self.buf = self.buf[cut:]
            break
        if not self.started:
            out = out.lstrip()
            self.started = bool(out)
        return out


async def chat(c: dict, messages: list[dict]) -> AsyncIterator[dict]:
    """逐段给出 {"t": 文字}，失败时给一条 {"error": 原因}。"""
    body = {"model": c["model"], "messages": messages, "stream": True, "max_tokens": c["max_tokens"]}
    seen, any_text = _Visible(), False
    try:
        async with asyncio.timeout(TOTAL), _client(c) as http, http.stream("POST", c["url"].rstrip("/") + "/chat/completions", json=body) as r:
            if r.status_code != 200:
                yield {"error": _reason(r.status_code, (await r.aread())[:4000])}
                return
            async for line in r.aiter_lines():
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                x = json.loads(line[5:])
                if x.get("error"):
                    yield {"error": str(x["error"])[:300]}
                    return
                piece = ((x.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                if s := seen.feed(piece):
                    any_text = True
                    yield {"t": s}
            if s := seen.feed("", last=True):
                any_text = True
                yield {"t": s}
        if not any_text:
            yield {"error": "empty"}
    except (httpx.HTTPError, TimeoutError, ValueError) as e:
        yield {"error": type(e).__name__}


async def models(c: dict) -> list[str]:
    async with _client(c) as http:
        r = await http.get(c["url"].rstrip("/") + "/models", timeout=10)
        if r.status_code != 200:
            raise ValueError(_reason(r.status_code, r.content[:4000]))
        return sorted(str(m["id"]) for m in r.json()["data"])[:500]


# ── 从正文里挑出和问题有关的几段 ─────────────────────────────
def passages(text: str, terms: list[str], size: int, best: int) -> str:
    """按段落切块，取命中词最多的几块，保持原来的先后。"""
    blocks, cur = [], ""
    for line in text.split("\n"):
        for i in range(0, max(1, len(line)), size):
            part = line[i:i + size]
            if cur and len(cur) + len(part) > size:
                blocks.append(cur)
                cur = ""
            cur += part + "\n"
    blocks.append(cur)
    low = [t.lower() for t in terms]
    rank = sorted(range(len(blocks)), key=lambda i: (-sum(min(3, blocks[i].lower().count(t)) for t in low), i))[:best]
    return "\n…\n".join(blocks[i].strip() for i in sorted(rank)).strip()


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def useful(terms: list[str]) -> list[str]:
    """去掉单个字母这类没有区分度的词。"""
    return list(dict.fromkeys(t for t in (x.strip() for x in terms) if len(t) > 1 or CJK.match(t)))[:16]
