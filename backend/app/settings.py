"""实例级规则：代码里只有声明和兜底默认值，实际值存数据库，管理面板可改、即时生效。"""
from sqlalchemy import select

from .models import Setting

# key: (类型, 默认值, 最小值, 最大值)
SPEC: dict[str, tuple] = {
    "allow_signup": (bool, True, None, None),              # 允许自由注册（首个账号总是允许）
    "allow_workspace_create": (bool, True, None, None),    # 普通用户能否新建工作区
    "session_days": (int, 30, 1, 365),                     # 登录保持天数
    "max_upload_mb": (int, 200, 1, 10240),                 # 单文件上传上限
    "trash_days": (int, 30, 0, 3650),                      # 回收站保留天数，0 = 永久
    "history_days": (int, 90, 0, 3650),                    # 历史版本保留天数，0 = 永久
    "history_interval_min": (int, 10, 1, 1440),            # 两个历史版本的最短间隔（分钟）
    "link_preview": (bool, True, None, None),              # 服务端抓取网址标题与封面
    "webhook_enabled": (bool, True, None, None),           # 自动化是否允许发 Webhook
    "webhook_allow_private": (bool, False, None, None),    # Webhook/预览是否允许访问内网地址
    "login_max_attempts": (int, 10, 3, 1000),              # 15 分钟内允许的登录失败次数
}


def get(db, key: str):
    row = db.get(Setting, key)
    return row.value if row is not None else SPEC[key][1]


def get_all(db) -> dict:
    stored = {s.key: s.value for s in db.scalars(select(Setting))}
    return {k: stored.get(k, spec[1]) for k, spec in SPEC.items()}


def update(db, patch: dict) -> dict:
    for k, v in patch.items():
        if k not in SPEC:
            raise ValueError(f"unknown setting: {k}")
        typ, _, lo, hi = SPEC[k]
        if typ is bool:
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be boolean")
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
