"""地名与坐标互查。经服务端转发：浏览器不直接暴露给第三方，结果也能缓存。"""
import json
import threading
import time
from collections import OrderedDict

from fastapi import APIRouter, Request

from .. import net, settings
from ..deps import CurUser, Db
from ..errors import ApiError
from ..util import fast

router = APIRouter(prefix="/api")
GAP = 1.05  # 公共 Nominatim 要求每秒不超过一次
_gate, _waiting, _last = threading.Lock(), threading.BoundedSemaphore(8), 0.0
_cache: OrderedDict[str, list] = OrderedDict()


def _item(x: dict) -> dict:
    full = str(x.get("display_name") or "")
    return {"name": str(x.get("name") or full.split(",")[0])[:300], "address": full[:500], "lat": round(float(x["lat"]), 7), "lng": round(float(x["lon"]), 7)}


@router.get("/geo")
def geo(request: Request, db: Db, _: CurUser, q: str = "", lat: float | None = None, lng: float | None = None):
    """q：按名字找，返回最多 8 个；lat+lng：查这个位置是哪里。"""
    global _last
    base, private = settings.get(db, "map_geocoder").rstrip("/"), settings.get(db, "webhook_allow_private")
    db.commit()  # 归还连接，后面可能要等一会儿
    if not base:
        raise ApiError(403, "geocoder_off")
    q = q.strip()[:300]
    if lat is not None and lng is not None:
        path, params = "/reverse", {"lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "zoom": 18}
    elif q:
        path, params = "/search", {"q": q, "limit": 8}
    else:
        return []
    lang = request.headers.get("accept-language", "")[:100]
    from urllib.parse import urlencode
    url = f"{base}{path}?{urlencode({**params, 'format': 'jsonv2'})}"
    key = f"{lang}|{url}"
    if key in _cache:
        _cache.move_to_end(key)
        return fast(_cache[key])
    if not _waiting.acquire(blocking=False):
        raise ApiError(429, "too_many_attempts", retry_after=5)
    try:
        with _gate:
            time.sleep(max(0.0, _last + GAP - time.monotonic()))
            _last = time.monotonic()
        _, _, body, status = net.fetch("GET", url, allow_private=private, max_bytes=300_000, headers={"Accept-Language": lang or "en", "Accept": "application/json"})
        data = json.loads(body) if status == 200 else None
        if data is None or isinstance(data, dict) and "lat" not in data and "error" not in data:
            raise ApiError(502, "fetch_failed", f"geocoder {status}")
        out = [_item(x) for x in (data if isinstance(data, list) else [data] if "lat" in data else [])]
    except (ValueError, KeyError, TypeError) as e:
        raise ApiError(502, "fetch_failed", "geocoder") from e
    finally:
        _waiting.release()
    _cache[key] = out
    while len(_cache) > 5000:
        _cache.popitem(last=False)
    return fast(out)
