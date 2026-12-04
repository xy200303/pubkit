#!/usr/bin/env bash
# 启动 / 重启本地 wxkit 服务（MCP + HTTP）
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${WXKIT_PORT:-8765}"
PID=$(ps -eo pid,args | grep "[u]vicorn wxkit.server:app" | awk '{print $1}' | head -1 || true)
if [ -n "${PID:-}" ]; then
  kill "$PID" 2>/dev/null || true
  sleep 2
fi

setsid nohup python3 -m uvicorn wxkit.server:app \
  --host 127.0.0.1 --port "$PORT" --log-level warning \
  > /tmp/wxkit.log 2>&1 < /dev/null &
disown

for _ in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null; then
    echo "wxkit up: http://127.0.0.1:$PORT/mcp"
    curl -s "http://127.0.0.1:$PORT/healthz"; echo
    exit 0
  fi
  sleep 0.5
done
echo "wxkit 启动失败，见 /tmp/wxkit.log" >&2
exit 1
