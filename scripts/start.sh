#!/usr/bin/env bash
# macOS and Linux equivalent of scripts/start.ps1.
set -euo pipefail
cd "$(dirname "$0")/.."
python=".venv/bin/python"
[ -x "$python" ] || { echo "Install the locked dependencies using README.md first." >&2; exit 1; }
[ -f frontend/dist/index.html ] || { echo "Build frontend first using npm run build." >&2; exit 1; }
if (exec 3<>/dev/tcp/127.0.0.1/8443) 2>/dev/null; then
  echo "Port 8443 is already in use." >&2; exit 1
fi
"$python" scripts/local.py || { echo "Database setup failed." >&2; exit 1; }
export MASARA_ENV=development
mkdir -p .local
nohup "$python" scripts/serve.py > .local/api.log 2> .local/api-error.log &
server=$!
disown "$server" 2>/dev/null || true
if ! "$python" scripts/ready.py || ! kill -0 "$server" 2>/dev/null; then
  echo "Local API failed readiness check." >&2; exit 1
fi
echo "Local application: https://127.0.0.1:8443/admin/login"
