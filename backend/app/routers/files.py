"""文件上传与读取。"""
import hashlib

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from .. import files, settings
from ..config import THUMBS_DIR
from ..db import read_session, write_session
from ..deps import CurUser, Db, OptUser
from ..errors import not_found
from ..models import CustomEmoji
from ..models import File as FileRow
from ..models import Workspace
from ..perms import COMMENT, VIEW, Access

router = APIRouter(prefix="/api")
MAX_PIXELS = 50_000_000  # 再大就不生成缩略图、直接给原图：很小的文件也能解出上亿像素，会撑爆内存


@router.post("/files")
def upload(user: CurUser, file: UploadFile = File(...), workspace_id: str = Form(...), page_id: str | None = Form(None)):
    with read_session() as db:
        a = Access(db, user.id)
        a.require_member(workspace_id)
        if page_id:
            a.require(page_id, COMMENT)
        limit = settings.get(db, "max_upload_mb") * 1048576
    with write_session() as db:
        f = files.store(db, workspace_id, user.id, file.filename or "file", iter(lambda: file.file.read(1 << 20), b""), page_id=page_id, max_bytes=limit, mime=file.content_type)
        return files.to_json(f)


def _is_public_asset(db, f: FileRow) -> bool:
    """用户头像、工作区图标对登录用户可见。只认本人上传的头像、本工作区的图标，填别人文件的地址不算数。"""
    from ..models import User
    u = files.url_of(f)
    return bool(db.scalar(select(User.id).where(User.avatar == u, User.id == f.created_by).limit(1)) or db.scalar(select(Workspace.id).where(Workspace.icon == u, Workspace.id == f.workspace_id).limit(1)))


@router.get("/files/{fid}/{name:path}")
def read(fid: str, name: str, db: Db, user: OptUser, w: int = 0, download: bool = False):
    f = db.get(FileRow, fid)
    if f is None:
        raise not_found("file")
    a = Access(db, user.id if user else None)
    ok = a.member_role(f.workspace_id) is not None or (f.page_id and f.page_id != "purged" and a.role(f.page_id) >= VIEW) or (user and _is_public_asset(db, f)) \
        or db.scalar(select(CustomEmoji.id).where(CustomEmoji.workspace_id == f.workspace_id, CustomEmoji.url == files.url_of(f)).limit(1)) is not None
    if not ok:
        raise not_found("file")
    path = files.blob_path(f.sha256)
    if not path.exists():
        raise not_found("file")
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; media-src 'self'; sandbox"}
    if f.mime == "application/pdf":
        headers.pop("Content-Security-Policy")  # 浏览器内置 PDF 阅读器在 sandbox 下无法工作
    if w and f.mime in ("image/png", "image/jpeg", "image/webp"):
        thumb = _thumb(path, f.sha256, min((x for x in (128, 320, 640, 1280, 1920) if x >= w), default=1920))
        if thumb:
            return FileResponse(thumb, media_type="image/webp", headers=headers)
    inline = f.mime in files.INLINE and not download
    if f.mime == "image/svg+xml" and not download:
        inline = True  # 配合上面的 CSP sandbox，直接打开也不会执行脚本
    return FileResponse(path, media_type="text/plain; charset=utf-8" if f.mime == "text/plain" else f.mime, filename=f.name, content_disposition_type="inline" if inline else "attachment", headers=headers)


def _thumb(path, sha: str, width: int):
    out = THUMBS_DIR / f"{sha}-{width}.webp"
    if out.exists():
        return out
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(path) as im:
            if im.width <= width or im.width * im.height > MAX_PIXELS or getattr(im, "is_animated", False):
                return None
            im = ImageOps.exif_transpose(im)
            im.thumbnail((width, width * 4))
            tmp = out.with_suffix(f".{hashlib.md5(str(id(im)).encode()).hexdigest()[:8]}.tmp")
            im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(tmp, "WEBP", quality=82)
            tmp.replace(out)
            return out
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return None
