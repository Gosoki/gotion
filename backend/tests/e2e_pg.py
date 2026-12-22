"""用内嵌 PostgreSQL 加 4 个工作进程跑前端的端到端测试：和正式多人部署同样的跑法。参数原样交给 playwright。"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver

WEB = Path(__file__).resolve().parents[2] / "webside"
with tempfile.TemporaryDirectory(prefix="gotion-e2e-pg-") as d, pgserver.get_server(d, cleanup_mode="stop") as pg:
    env = {**os.environ, "GOTION_DATABASE_URL": pg.get_uri(), "GOTION_WORKERS": "4"}
    code = subprocess.run(["npx", "playwright", "test", *sys.argv[1:]], cwd=WEB, env=env).returncode
sys.exit(code)
