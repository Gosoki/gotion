"""结构性配置：只放改了必须重启的项。会影响业务结果的规则一律放数据库 settings 表（见 settings.py）。"""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
WEB_DIST = Path(os.environ.get("GOTION_WEB_DIST", BACKEND_DIR.parent / "webside" / "dist"))

DATA_DIR = Path(os.environ.get("GOTION_DATA_DIR", BACKEND_DIR / "data"))
FILES_DIR = DATA_DIR / "files"
THUMBS_DIR = DATA_DIR / "thumbs"
# 自动备份放哪里。指到另一块硬盘或 NAS，附件也会一起复制过去
BACKUP_DIR = Path(os.environ.get("GOTION_BACKUP_DIR", DATA_DIR / "backups"))

DATABASE_URL = os.environ.get("GOTION_DATABASE_URL", f"sqlite:///{DATA_DIR / 'gotion.db'}")
if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.split("://", 1)[1]
IS_SQLITE = DATABASE_URL.startswith("sqlite")

HOST = os.environ.get("GOTION_HOST", "0.0.0.0")
PORT = int(os.environ.get("GOTION_PORT", "8900"))
# 工作进程数。SQLite 只能单进程（实时事件在进程内派发）；PostgreSQL 建议设为 CPU 核数
WORKERS = 1 if IS_SQLITE else max(1, int(os.environ.get("GOTION_WORKERS", "1")))

# 旧版（纯表格时代）的数据库，首个账号注册时只读导入
LEGACY_DB = Path(os.environ.get("GOTION_LEGACY_DB", BACKEND_DIR / "gotion.db"))

for _d in (DATA_DIR, FILES_DIR, THUMBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
