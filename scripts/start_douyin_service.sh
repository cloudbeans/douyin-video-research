#!/usr/bin/env bash
set -euo pipefail

PORT="${PORT:-18070}"
HOST="${HOST:-127.0.0.1}"
LOG_DIR="${HOME}/.agent-reach/logs"
RUN_DIR="${HOME}/.agent-reach/run"
PID_FILE="${RUN_DIR}/douyin-mcp.pid"
LOG_FILE="${LOG_DIR}/douyin-mcp.log"

mkdir -p "${LOG_DIR}" "${RUN_DIR}"

if lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "douyin-mcp 已在 ${HOST}:${PORT} 运行"
  exit 0
fi

nohup python3 -c "from douyin_mcp_server.server import mcp; mcp.settings.host='${HOST}'; mcp.settings.port=${PORT}; mcp.run(transport='streamable-http')" \
  > "${LOG_FILE}" 2>&1 &

echo $! > "${PID_FILE}"
sleep 2

if lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "douyin-mcp 已启动: ${HOST}:${PORT}"
  echo "pid=$(cat "${PID_FILE}")"
else
  echo "douyin-mcp 启动失败，请检查 ${LOG_FILE}" >&2
  exit 1
fi
