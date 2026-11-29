#!/bin/bash
# Double-click in Finder: starts linkcheck and opens it in the browser.
# Close this window (or press Ctrl+C) to stop it.

cd "$(dirname "$0")" || exit 1

say() { printf '\n%s\n' "$1"; }
fail() { say "$1"; say "Press Return to close this window."; read -r _; exit 1; }

# First run on a new Mac: build the Python environment and download the data files.
if [ ! -x .venv/bin/uvicorn ]; then
  command -v uv >/dev/null 2>&1 || fail "First-time setup needs the free tool 'uv' (https://docs.astral.sh/uv/). Ask the person who set this up to install it, then double-click this file again."
  say "First-time setup (one minute)..."
  uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r requirements.txt \
    || fail "Setup failed. Check the internet connection and try again."
fi
if [ ! -f data/confusables.txt ]; then
  say "Downloading the data lists (checked against fixed checksums)..."
  .venv/bin/python scripts/fetch_data.py || fail "Could not download the data lists. Check the internet connection and try again."
fi

# First free port from 8001 up, so another program on 8000 never gets in the way.
PORT=8001
while lsof -i ":$PORT" >/dev/null 2>&1; do PORT=$((PORT + 1)); [ "$PORT" -gt 8020 ] && fail "No free port found."; done

.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --no-access-log &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null' EXIT INT TERM HUP

for _ in $(seq 1 60); do
  curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 && break
  kill -0 "$SERVER" 2>/dev/null || fail "linkcheck stopped while starting. See the messages above."
  sleep 1
done

say "linkcheck is running at http://127.0.0.1:$PORT"
say "Leave this window open while you use it. Close it to stop linkcheck."
[ -z "$LINKCHECK_NO_OPEN" ] && open "http://127.0.0.1:$PORT"
wait "$SERVER"
