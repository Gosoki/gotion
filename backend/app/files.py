"""文件存储：按内容哈希去重落盘。"""
import hashlib
import mimetypes
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from .config import FILES_DIR, THUMBS_DIR
from .models import File
from .util import new_id, now

mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("text/markdown", ".md")
# 只有这些类型允许浏览器内联显示；其余一律下载，防止上传的 HTML/SVG 在本站域名下执行脚本
INLINE = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif", "image/bmp", "image/x-icon", "video/mp4", "video/webm", "video/quicktime", "video/ogg", "audio/mpeg", "audio/mp4", "audio/ogg",
          "audio/wav", "audio/x-wav", "audio/webm", "audio/aac", "audio/flac", "application/pdf", "text/plain"}

WIDTHS = (128, 320, 640, 1280, 1920)  # 缩略图只生成这几档


def blob_path(sha: str) -> Path:
    return FILES_DIR / sha[:2] / sha


def remove(sha: str) -> None:
    """删掉内容本身和它的缩略图。"""
    blob_path(sha).unlink(missing_ok=True)
    for w in WIDTHS:
        (THUMBS_DIR / f"{sha}-{w}.webp").unlink(missing_ok=True)


def url_of(f: File) -> str:
    return f"/api/files/{f.id}/{quote(f.name)}"


def store(db, ws_id: str, user_id: str | None, name: str, chunks, *, page_id: str | None = None, max_bytes: int, mime: str | None = None, fid: str | None = None) -> File:
    from .errors import ApiError
    h, size = hashlib.sha256(), 0
    fd, tmp = tempfile.mkstemp(dir=FILES_DIR)
    try:
        with os.fdopen(fd, "wb") as out:
            for part in chunks:
                size += len(part)
                if size > max_bytes:
                    raise ApiError(413, "file_too_large", max_mb=max_bytes // 1048576)
                h.update(part)
                out.write(part)
        sha = h.hexdigest()
        dest = blob_path(sha)
        db.connection()  # SQLite 在这里拿到写锁：后台清理不会在「已经有了」和登记之间把它删掉
        if dest.exists():
            os.unlink(tmp)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    name = (os.path.basename((name or "file").replace("\\", "/")) or "file")[:200]
    guessed = mimetypes.guess_type(name)[0]
    f = File(id=fid or new_id(), workspace_id=ws_id, page_id=page_id, name=name, mime=(guessed or mime or "application/octet-stream")[:150], size=size, sha256=sha, created_by=user_id, created_at=now())
    db.add(f)
    db.flush()
    return f


def to_json(f: File) -> dict:
    return {"id": f.id, "name": f.name, "mime": f.mime, "size": f.size, "url": url_of(f)}
