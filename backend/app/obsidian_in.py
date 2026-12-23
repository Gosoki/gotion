"""Obsidian 等本地笔记的写法：开头的属性区、![[附件]]、==高亮==、%%注释%%。交给普通 Markdown 解析之前先理顺。"""
import json
import re
from datetime import date, datetime

import yaml

_FRONT = re.compile(r"\A\ufeff?---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)
_CODE = re.compile(r"(^(?:```|~~~).*?^(?:```|~~~)[^\n]*$|`[^`\n]+`)", re.S | re.M)
_EMBED = re.compile(r"!\[\[([^\[\]|\n#]+?)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
_MARK = re.compile(r"==(?=\S)([^=\n]+?)(?<=\S)==")
MEDIA = re.compile(r"\.(png|jpe?g|gif|webp|svg|bmp|avif|heic|mp4|webm|mov|mkv|ogv|mp3|wav|m4a|ogg|flac|3gp|pdf|zip|docx?|xlsx?|pptx?|csv)$", re.I)


class _Loader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.events.AliasEvent):  # 别名能把几百字节撑成几个 GB
            raise yaml.YAMLError("alias")
        return super().compose_node(parent, index)


def front_matter(text: str) -> tuple[dict, str]:
    """（属性, 其余正文）。认不出来就原样返回。"""
    text = text.replace("\r\n", "\n")
    m = _FRONT.match(text)
    if not m or len(m[1]) > 50_000:
        return {}, text
    try:
        # [[链接]] 不加引号时，YAML 会读成两层列表
        meta = yaml.load(re.sub(r"(?m)^(\s*(?:-|[^\s:#][^:\n]*:)[ \t]+)(\[\[[^\[\]\n]+\]\])[ \t]*$", r'\1"\2"', m[1]), _Loader)  # noqa: S506
    except (yaml.YAMLError, ValueError, RecursionError):
        return {}, text
    if not isinstance(meta, dict) or not meta:
        return ({}, text[m.end():]) if meta is None else ({}, text)
    return {str(k)[:200]: v for k, v in list(meta.items())[:100]}, text[m.end():]


def plain(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, list):
        return ", ".join(filter(None, (plain(x) for x in v)))
    return json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, dict) else str(v).strip()


def is_list(v) -> bool:
    return isinstance(v, list) and all(not isinstance(x, (list, dict)) and "[[" not in str(x) for x in v)


def no_code(text: str) -> str:
    return _CODE.sub("", text)


def prepare(text: str) -> str:
    def fix(s: str) -> str:
        s = re.sub(r"%%.*?%%", "", s, flags=re.S)
        s = _EMBED.sub(lambda m: f"![{'' if re.fullmatch(r'[0-9x ]*', m[3] or '') else m[3]}](<{m[1].strip()}>)" if MEDIA.search(m[1]) else m[0] if re.fullmatch(r"[0-9a-f]{32}", m[1]) else f"[[{m[1]}{m[2] or ''}]]", s)
        return re.sub(r"(?m)[ \t]+\^[A-Za-z0-9-]+[ \t]*$", "", s)  # 块引用的记号
    return "".join(x if i % 2 else fix(x) for i, x in enumerate(_CODE.split(text)))


def highlight(js: dict) -> dict:
    """==文字== 变成高亮。"""
    def visit(nodes):
        out = []
        for n in nodes:
            if n.get("content"):
                n = {**n, "content": n["content"] if n["type"] == "codeBlock" else visit(n["content"])}
            marks = n.get("marks") or []
            if n.get("type") != "text" or "==" not in n["text"] or any(m["type"] == "code" for m in marks):
                out.append(n)
                continue
            for i, s in enumerate(_MARK.split(n["text"])):
                if s:
                    out.append({**n, "text": s, **({"marks": [*marks, {"type": "highlight", "attrs": {"color": "yellow"}}]} if i % 2 else {})})
        return out
    return {**js, "content": visit(js.get("content") or [])}
