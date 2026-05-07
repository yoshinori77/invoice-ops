#!/bin/zsh
set -euo pipefail

ROOT="${INVOICE_OPS_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
CONFIG="${INVOICE_OPS_CONFIG:-$ROOT/config/projects.json}"
PROJECTS="${INVOICE_OPS_PROJECTS:-all}"
CREATE_DRAFT="${INVOICE_OPS_CREATE_DRAFT:-0}"
REFRESH_FREEE_TOKEN="${INVOICE_OPS_REFRESH_FREEE_TOKEN:-0}"
LOG_DIR="$HOME/Library/Logs/invoice-ops"
mkdir -p "$LOG_DIR"

cd "$ROOT"

if [[ -f "$ROOT/.env.local" ]]; then
  set -a
  source "$ROOT/.env.local"
  set +a
fi

export LANG="en_US.UTF-8"
export LC_ALL="en_US.UTF-8"
export LC_CTYPE="en_US.UTF-8"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PYTHONPATH="$ROOT/src"

if command -v open-chrome-mcp >/dev/null 2>&1; then
  open-chrome-mcp
else
  CHROME_APP="${CHROME_CANARY_APP:-/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary}"
  CHROME_PROFILE="${CHROME_MCP_PROFILE:-$HOME/Library/Application Support/ChromeMCPProfile}"
  CHROME_PORT="${CHROME_MCP_PORT:-9223}"
  if ! curl -fsS "http://127.0.0.1:${CHROME_PORT}/json/version" >/dev/null 2>&1; then
    mkdir -p "$CHROME_PROFILE"
    nohup "$CHROME_APP" \
      --remote-debugging-port="$CHROME_PORT" \
      --user-data-dir="$CHROME_PROFILE" \
      --no-first-run \
      --no-default-browser-check \
      about:blank >"$LOG_DIR/chrome.out.log" 2>"$LOG_DIR/chrome.err.log" &
    sleep 3
  fi
fi

monthly_args=(
  --config "$CONFIG"
  monthly run
  --month previous
  --projects "$PROJECTS"
  --notify
)

if [[ "$CREATE_DRAFT" == "1" ]]; then
  if [[ "${INVOICE_OPS_ALLOW_FREEE_WRITE:-0}" != "1" ]]; then
    echo "blocked: set both INVOICE_OPS_CREATE_DRAFT=1 and INVOICE_OPS_ALLOW_FREEE_WRITE=1 to create freee drafts" >&2
    exit 3
  fi
  monthly_args+=(--create-draft)
fi

if [[ "$REFRESH_FREEE_TOKEN" == "1" ]]; then
  monthly_args+=(--refresh-freee-token)
fi

python3 -m invoice_ops.cli "${monthly_args[@]}"
