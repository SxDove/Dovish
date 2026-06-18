#!/bin/bash
# Dovish 量化分析系统 — 一键启动脚本 (Bash 版)

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"

echo "========================================"
echo "  Dovish 量化分析系统 — 一键启动"
echo "========================================"
echo ""

# ── 后端 ──
echo "[1/2] 启动后端 (FastAPI) ..."
cd "$BACKEND_DIR"

PYTHON="python"
if [ -f ".venv/Scripts/python.exe" ]; then
    PYTHON=".venv/Scripts/python.exe"
elif [ -f ".venv/bin/python" ]; then
    PYTHON=".venv/bin/python"
fi

# 后台运行后端
$PYTHON -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload > "$ROOT/backend.log" 2>&1 &
BACKEND_PID=$!
echo "  后端 PID: $BACKEND_PID"

sleep 3

# ── 前端 ──
echo "[2/2] 启动前端 (Next.js) ..."
cd "$FRONTEND_DIR"

if [ ! -d "node_modules" ]; then
    echo "  [!] 未安装前端依赖，正在安装..."
    npm install
fi

# 后台运行前端
npx next dev -p 3000 > "$ROOT/frontend.log" 2>&1 &
FRONTEND_PID=$!
echo "  前端 PID: $FRONTEND_PID"

echo ""
echo "========================================"
echo "   启动完成！"
echo ""
echo "   后端地址: http://localhost:8000"
echo "   前端地址: http://localhost:3000"
echo "   健康检查: http://localhost:8000/health"
echo ""
echo "   日志文件:"
echo "     backend.log"
echo "     frontend.log"
echo ""
echo "   停止服务: kill $BACKEND_PID $FRONTEND_PID"
echo "========================================"

# 打开浏览器
sleep 2
start http://localhost:3000 2>/dev/null || xdg-open http://localhost:3000 2>/dev/null || echo "  请在浏览器中打开 http://localhost:3000"

# 等待任意子进程结束
wait
