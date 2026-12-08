#!/usr/bin/env bash
# macOS and Linux equivalent of scripts/stop.ps1.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local
touch .local/development.stop
running=1
for _ in $(seq 1 30); do
  if (exec 3<>/dev/tcp/127.0.0.1/8443) 2>/dev/null; then sleep 0.25; else running=0; break; fi
done
if [ "$running" -eq 1 ]; then
  echo "API still running. Database shutdown cancelled." >&2; exit 1
fi
.venv/bin/python scripts/local.py stop-db || { echo "Could not stop the dedicated database." >&2; exit 1; }
echo "MASARA OS stopped."
