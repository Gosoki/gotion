"""实例级规则：代码里只有声明和兜底默认值，实际值存数据库，管理面板可改、即时生效。"""
from sqlalchemy import select

from .models import Setting

# key: (类型, 默认值, 最小值, 最大值)
SPEC: dict[str, tuple] = {
    "allow_signup": (bool, True, None, None),              # 允许自由注册（首个账号总是允许）
    "signup_hourly_max": (int, 20, 0, 100_000),             # 同一个 IP 每小时最多注册几个账号，0 = 不限；整间办公室常共用一个 IP
    "allow_workspace_create": (bool, True, None, None),    # 普通用户能否新建工作区
    "session_days": (int, 30, 1, 365),                     # 登录保持天数
    "max_upload_mb": (int, 200, 1, 10240),                 # 单文件上传上限
    "trash_days": (int, 30, 0, 3650),                      # 回收站保留天数，0 = 永久
    "history_days": (int, 90, 0, 3650),                    # 历史版本保留天数，0 = 永久
    "history_full_days": (int, 7, 0, 3650),                # 这么多天以内的历史版本全留，更早的每天只留最后一个，0 = 一直全留
    "history_interval_min": (int, 10, 1, 1440),            # 两个历史版本的最短间隔（分钟）
    "activity_days": (int, 0, 0, 3650),                    # 条目与页面动态保留天数，0 = 永久
    "audit_days": (int, 365, 0, 3650),                     # 操作记录保留天数，0 = 永久
    "backup_days": (int, 7, 0, 365),                       # 每天自动备份一次（SQLite），保留多少天，0 = 不自动备份
    "link_preview": (bool, True, None, None),              # 服务端抓取网址标题与封面
    "webhook_enabled": (bool, True, None, None),           # 自动化是否允许发 Webhook
    "webhook_allow_private": (bool, False, None, None),    # Webhook/预览是否允许访问内网地址
    "hook_hourly_max": (int, 600, 0, 100_000),             # 每个入站 Webhook 每小时最多触发几次，0 = 全部关闭
    "calendar_past_days": (int, 365, 0, 36_500),           # 日历订阅里保留多少天以前的条目
    "calendar_refresh_min": (int, 30, 1, 1440),            # 总日历里的外部日历，隔多少分钟重新取一次
    "calendar_sources_max": (int, 20, 0, 200),             # 每人最多接入几个外部日历，0 = 关闭
    "login_max_attempts": (int, 10, 3, 1000),              # 15 分钟内允许的登录失败次数
    # 单点登录（OpenID Connect）。地址和客户端 ID 都填了才启用
    "oidc_issuer": (str, "", True, 300),                   # 身份服务地址，如 https://auth.example.com/application/o/gotion/
    "oidc_client_id": (str, "", True, 300),
    "oidc_client_secret": (str, "", True, 500),
    "oidc_name": (str, "", True, 60),                      # 登录按钮上显示的名字
    "oidc_signup": (bool, True, None, None),               # 第一次来的人自动建账号，不受「允许注册」限制
    "oidc_trust_email": (bool, False, None, None),         # 身份服务没有声明邮箱已验证时也相信它
    # 地图：默认用 OpenStreetMap 的公共服务，流量大时应换成自己的或付费的
    "map_tiles": (str, "https://tile.openstreetmap.org/{z}/{x}/{y}.png", None, 500),
    "map_attribution": (str, "© OpenStreetMap contributors", None, 200),
    "map_link": (str, "https://www.google.com/maps/search/?api=1&query={lat},{lng}", None, 500),  # 「在地图中打开」
    "map_geocoder": (str, "https://nominatim.openstreetmap.org", True, 300),  # 地名查坐标（Nominatim 接口），留空 = 关闭
    # AI：OpenAI 兼容接口（如 Ollama 的 http://localhost:11434/v1）。地址和模型都填了才启用，内容只发到这个地址
    "ai_url": (str, "", True, 300),
    "ai_model": (str, "", True, 200),
    "ai_key": (str, "", True, 500),
    "ai_prompt": (str, "", True, 2000),                    # 附加在每次请求前面的要求，如语气、术语
    "ai_context_chars": (int, 12_000, 1000, 400_000),      # 一次最多给模型看多少字，小模型要调低
    "ai_max_tokens": (int, 2000, 100, 32_000),             # 一次最多写多长
    "ai_hourly_max": (int, 200, 0, 100_000),               # 每人每小时次数，0 = 不限
    # 语音转文字：OpenAI 兼容的 /audio/transcriptions 接口（如本机的 speaches），留空 = 关闭
    "stt_url": (str, "", True, 300),
    "stt_model": (str, "", True, 200),
    "stt_key": (str, "", True, 500),
}
PLAIN = {"oidc_client_id", "oidc_client_secret", "oidc_name", "map_attribution", "ai_model", "ai_key", "ai_prompt", "stt_model", "stt_key"}  # 不是网址的文字项
SECRET, MASK = {"ai_key", "stt_key", "oidc_client_secret"}, "••••••••"  # 只能改、不能读回来


def get(db, key: str):
    row = db.get(Setting, key)
    return row.value if row is not None else SPEC[key][1]


def get_all(db) -> dict:
    stored = {s.key: s.value for s in db.scalars(select(Setting))}
    return {k: MASK if k in SECRET and stored.get(k) else stored.get(k, spec[1]) for k, spec in SPEC.items()}


def update(db, patch: dict) -> dict:
    for k, v in patch.items():
        if k not in SPEC:
            raise ValueError(f"unknown setting: {k}")
        if k in SECRET and v == MASK:
            continue
        typ, _, lo, hi = SPEC[k]
        if typ is bool:
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be boolean")
        elif typ is str:
            if not isinstance(v, str):
                raise ValueError(f"{k} must be string")
            v = v.strip()[:hi]
            if not v and not lo:
                v = SPEC[k][1]  # 清空 = 恢复默认；lo 为 True 的允许留空
            if v and k not in PLAIN and not v.startswith(("https://", "http://")):
                raise ValueError(f"{k} must be a URL")
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{k} must be number")
            v = max(lo, min(hi, int(v)))
        row = db.get(Setting, k)
        if row is None:
            db.add(Setting(key=k, value=v))
        else:
            row.value = v
    db.flush()
    return get_all(db)
