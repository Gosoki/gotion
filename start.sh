#!/bin/bash
# GameCharTable 启动脚本

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
WEBSIDE_DIR="$PROJECT_DIR/webside"

echo "═══════════════════════════════════════════"
echo "  GameCharTable 游戏角色表格管理系统"
echo "  后端: http://localhost:8900"
echo "  前端: http://localhost:9700"
echo "═══════════════════════════════════════════"

if ! command -v python3 &>/dev/null; then
  echo "[错误] 未找到 python3"
  exit 1
fi

if [ ! -d "$BACKEND_DIR/.venv" ]; then
  echo "[后端] 创建虚拟环境..."
  python3 -m venv "$BACKEND_DIR/.venv"
  # 用 python -m pip，避免 venv 被移动/拷贝后 pip 脚本 shebang 指向旧路径
  "$BACKEND_DIR/.venv/bin/python" -m pip install -r "$BACKEND_DIR/requirements.txt" -q
fi

if [ ! -d "$WEBSIDE_DIR/node_modules" ]; then
  echo "[前端] 安装依赖..."
  cd "$WEBSIDE_DIR" && npm install
fi

echo "[后端] 启动中..."
cd "$BACKEND_DIR" && "$BACKEND_DIR/.venv/bin/python" -m uvicorn main:app --host 0.0.0.0 --port 8900 &
BACKEND_PID=$!
# 无论脚本如何退出（含 Ctrl+C）都回收后端进程
trap 'kill $BACKEND_PID 2>/dev/null' EXIT INT TERM

# 等后端真正就绪（最多 15 秒），替代盲等
for _ in $(seq 1 30); do
  curl -s http://localhost:8900/api/health > /dev/null 2>&1 && break
  sleep 0.5
done
curl -s http://localhost:8900/api/init-demo > /dev/null 2>&1 || true

echo "[前端] 启动中 http://localhost:9700"
cd "$WEBSIDE_DIR" && npm run dev
