#!/bin/bash
# Flare installer for Linux. Everything goes in your home folder: no password, and it never touches any
# Python you already have. Running it again updates Flare and keeps your resume, answers and history.
set -euo pipefail

REPO="https://github.com/jpfunnyb/Flare_Job_Apply"
ROOT="${HOME:?}/.flare-app"
PY_VER="3.12.16"
PY_REL="20261215"

say()  { printf '\n\033[1;33m%s\033[0m\n' "$1"; }
fail() { printf '\n\033[1;31mFlare was not installed.\033[0m %s\n' "$1" >&2; exit 1; }

find_source() {      # the unzipped folder this script sits in, or a fresh download from GitHub
  SRC=""
  local here="${BASH_SOURCE[0]:-}" d
  if [ -n "$here" ] && [ -f "$here" ]; then
    here="$(cd "$(dirname "$here")" && pwd)"
    for d in "$here" "$here/.."; do
      if [ -f "$d/jobops/__init__.py" ]; then SRC="$(cd "$d" && pwd)"; return; fi
    done
  fi
  say "Downloading Flare..."
  curl -fsSL "$REPO/archive/refs/heads/main.tar.gz" -o "$WORK/flare.tgz" || fail "Couldn't download it. Check your internet and try again."
  mkdir -p "$WORK/src"
  tar -xzf "$WORK/flare.tgz" -C "$WORK/src" --strip-components 1
  SRC="$WORK/src"
}

stop_running() {     # ask a running copy to close (it shuts its bots down first)
  pkill -TERM -f "$ROOT/.*-m jobops" 2>/dev/null || return 0
  echo "Closing the copy of Flare that's open..."
  local i
  for i in $(seq 1 45); do pgrep -f "$ROOT/.*-m jobops" >/dev/null || return 0; sleep 1; done
  fail "Flare is still open. Close it and run this again."
}

install_python() {
  if [ "$(cat "$ROOT/python/.flare-version" 2>/dev/null || true)" = "$PY_VER+$PY_REL" ]; then return; fi
  say "Getting Flare's private copy of Python..."
  local url="https://github.com/astral-sh/python-build-standalone/releases/download/$PY_REL"
  curl -fL --progress-bar "$url/cpython-$PY_VER%2B$PY_REL-$TARGET-install_only_stripped.tar.gz" -o "$WORK/py.tgz" \
    || fail "Couldn't download Python. Check your internet and try again."
  [ "$(sha256sum "$WORK/py.tgz" | cut -d' ' -f1)" = "$PY_SHA" ] || fail "The Python download was damaged. Try again."
  rm -rf "${ROOT:?}/python"
  tar -xzf "$WORK/py.tgz" -C "$ROOT"
  echo "$PY_VER+$PY_REL" > "$ROOT/python/.flare-version"
}

copy_app() {
  say "Copying Flare..."
  rm -rf "${ROOT:?}/app.new"
  mkdir -p "$ROOT/app.new"
  cp -R "$SRC/jobops" "$SRC/installer" "$SRC/requirements.txt" "$SRC/LICENSE.txt" "$ROOT/app.new/"
  rm -rf "${ROOT:?}/app"
  mv "$ROOT/app.new" "$ROOT/app"
  "$ROOT/python/bin/python3" -m pip install -q --disable-pip-version-check --no-warn-script-location \
    -r "$ROOT/app/requirements.txt" certifi || fail "Couldn't download the parts Flare needs. Check your internet and try again."
}

write_commands() {
  cat > "$ROOT/flare" <<'EOS'
#!/bin/bash
# Starts Flare in the background. Add --wait to keep it in this window and see its messages.
ROOT="$HOME/.flare-app"
PY="$ROOT/python/bin/python3"
cd "$ROOT/app" || exit 1
[ -n "${SSL_CERT_FILE:-}" ] || export SSL_CERT_FILE="$("$PY" -m certifi)"
if [ "${1:-}" = "--wait" ]; then shift; exec "$PY" -m jobops "$@"; fi
mkdir -p "$HOME/.flare"
exec "$PY" - "$PY" "$HOME/.flare/flare.log" "$@" <<'PYEOF'
import subprocess, sys
py, log, args = sys.argv[1], sys.argv[2], sys.argv[3:]
with open(log, "a") as f:
    subprocess.Popen([py, "-u", "-m", "jobops", *args], stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
PYEOF
EOS
  cat > "$ROOT/uninstall" <<'EOS'
#!/bin/bash
# Removes Flare. Your resume, answers and history stay in ~/.flare unless you add --all.
pkill -TERM -f "${HOME:?}/.flare-app/.*-m jobops" 2>/dev/null && sleep 5
rm -f "${HOME:?}/.local/bin/flare" "${HOME:?}/.local/share/applications/flare.desktop"
rm -rf "${HOME:?}/.flare-app"
if [ "${1:-}" = "--all" ]; then rm -rf "${HOME:?}/.flare"; echo "Flare and all its data are gone."
else echo "Flare is removed. Your data is still in ~/.flare (delete that folder to erase it)."; fi
EOS
  chmod +x "$ROOT/flare" "$ROOT/uninstall"
}

make_menu_entry() {
  mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
  ln -sf "$ROOT/flare" "$HOME/.local/bin/flare"
  cat > "$HOME/.local/share/applications/flare.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=Flare
Comment=Free job applications on autopilot
Exec="$ROOT/flare"
Icon=$ROOT/app/installer/flare.png
Terminal=false
Categories=Office;
EOS
}

main() {
  [ "$(uname -s)" = "Linux" ] || fail "This installer is for Linux. Use the Mac or Windows one instead."
  command -v curl >/dev/null || fail "Install curl first (for example: sudo apt install curl)."
  case "$(uname -m)" in
    x86_64)  TARGET="x86_64-unknown-linux-gnu";  PY_SHA="482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad" ;;
    aarch64) TARGET="aarch64-unknown-linux-gnu"; PY_SHA="377068f63325422b75679c9c1b3f9a73d5630ea545b289cfe4bc6b969dfd1c20" ;;
    *) fail "Flare needs a 64-bit Intel, AMD or ARM computer." ;;
  esac
  WORK="$(mktemp -d)"
  trap 'rm -rf "${WORK:?}"' EXIT
  mkdir -p "$ROOT"
  find_source; stop_running; install_python; copy_app; write_commands; make_menu_entry
  if ! command -v google-chrome >/dev/null && ! command -v microsoft-edge >/dev/null; then
    say "Getting a browser for the bots (you don't have Chrome)..."
    "$ROOT/python/bin/python3" -m playwright install chromium || fail "Couldn't download the browser. Install Google Chrome, then run this again."
    echo "If the bots' browser won't open, run:  sudo $ROOT/python/bin/python3 -m playwright install-deps chromium"
  fi
  say "Done! Flare is in your app menu."
  echo "You can also start it from a terminal with:  ~/.flare-app/flare"
  if [ -z "${FLARE_NO_START:-}" ]; then "$ROOT/flare"; fi
}
main
