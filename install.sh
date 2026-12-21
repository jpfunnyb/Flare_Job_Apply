#!/usr/bin/env bash
# Flare installer for macOS and Linux. Needs Python 3.10+ (macOS: install from python.org).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT="$HOME/.flare-app"
echo "Installing Flare to $ROOT ..."
mkdir -p "$ROOT"
rsync -a --delete --exclude tests --exclude .git "$SRC/" "$ROOT/app/"
PY="$(command -v python3 || true)"
[ -z "$PY" ] && { echo "Python 3 not found. Install it from https://www.python.org/downloads/ and run this again."; exit 1; }
"$PY" -m venv "$ROOT/venv"
"$ROOT/venv/bin/pip" install -q --upgrade pip
"$ROOT/venv/bin/pip" install -q -r "$ROOT/app/requirements.txt"
if ! command -v google-chrome >/dev/null && [ ! -d "/Applications/Google Chrome.app" ]; then
  "$ROOT/venv/bin/python" -m playwright install chromium
fi
cat > "$ROOT/flare" <<EOF
#!/usr/bin/env bash
cd "$ROOT/app" && exec "$ROOT/venv/bin/python" -m jobops "\$@"
EOF
chmod +x "$ROOT/flare"
mkdir -p "$HOME/.local/bin" && ln -sf "$ROOT/flare" "$HOME/.local/bin/flare"
echo "Done. Start Flare any time with:  $ROOT/flare"
"$ROOT/flare" &
