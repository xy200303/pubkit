#!/usr/bin/env bash
# 启动飞书 IM 桥：只导出 .env 里的 LARK_* / DM_POLICY / GROUP_* 等，避免 source 整个文件
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/tools/dsh-im-channel"
while IFS='=' read -r k v; do
  case "$k" in
    LARK_*|DM_POLICY|GROUP_POLICY|GROUP_ALLOW_FROM|STREAM_*|REACTION_*|ALLOW_*|DSH_BIN|DSH_HOME)
      v="${v%\"}"; v="${v#\"}"
      export "$k=$v" ;;
  esac
done < "$ROOT/.env"
[ -z "${LARK_APP_SECRET:-}" ] && { echo "缺少 LARK_APP_SECRET（填在 .env）" >&2; exit 1; }
exec node src/index.js
