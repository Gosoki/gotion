#!/bin/bash
# Gotion 启动脚本
#   ./start.sh       正式使用：缺依赖就装、前端有改动就重新构建，然后单进程提供全部服务
#   ./start.sh dev   开发：后端 + Vite 热更新
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACK="$ROOT/backend"
WEB="$ROOT/webside"
PORT="${GOTION_PORT:-8900}"
WEB_PORT="${GOTION_WEB_PORT:-9700}"

die() { echo "[错误] $1" >&2; exit 1; }

# ── 后端依赖：requirements.txt 变了才重装 ──
if [ ! -x "$BACK/.venv/bin/python" ]; then
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then PY="$c"; break; fi
  done
  [ -n "$PY" ] || die "需要 Python 3.11 或更新的版本"
  echo "[后端] 创建虚拟环境（$PY）"
  "$PY" -m venv "$BACK/.venv"
fi
if ! cmp -s "$BACK/requirements.txt" "$BACK/.venv/.installed"; then
  echo "[后端] 安装依赖"
  # 用 python -m pip，避免 .venv 被移动后 pip 脚本里的旧路径失效
  "$BACK/.venv/bin/python" -m pip install -q -r "$BACK/requirements.txt"
  cp "$BACK/requirements.txt" "$BACK/.venv/.installed"
fi

# ── 前端依赖与构建 ──
need_node() { command -v npm >/dev/null || die "需要 Node.js 22 或更新的版本"; }
web_deps() {
  need_node
  if [ ! -d "$WEB/node_modules" ] || [ "$WEB/package-lock.json" -nt "$WEB/node_modules/.package-lock.json" ]; then
    echo "[前端] 安装依赖"
    (cd "$WEB" && npm ci --no-audit --no-fund)
  fi
}

if [ "$1" = "dev" ]; then
  web_deps
  (cd "$BACK" && exec .venv/bin/python main.py) &
  API=$!
  # 无论脚本如何退出（含 Ctrl+C）都回收后端进程
  trap 'kill $API 2>/dev/null || true' EXIT INT TERM
  echo "[开发] 打开 http://localhost:$WEB_PORT"
  cd "$WEB" && GOTION_BACKEND="http://127.0.0.1:$PORT" GOTION_WEB_PORT="$WEB_PORT" npm run dev
elif [ -z "$1" ]; then
  if [ ! -f "$WEB/dist/index.html" ] || [ -n "$(cd "$WEB" && find src public index.html vite.config.ts package-lock.json -newer dist/index.html -print -quit)" ]; then
    web_deps
    echo "[前端] 构建"
    (cd "$WEB" && npm run build >/dev/null) || die "前端构建失败，在 webside 目录执行 npm run build 查看原因"
  fi
  echo "[Gotion] 打开 http://localhost:$PORT"
  cd "$BACK" && exec .venv/bin/python main.py
else
  die "用法：./start.sh [dev]"
fi
