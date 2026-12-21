#!/bin/bash
# Flare installer for Mac. Everything goes in your home folder: no password, and it never touches any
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
  [ "$(shasum -a 256 "$WORK/py.tgz" | cut -d' ' -f1)" = "$PY_SHA" ] || fail "The Python download was damaged. Try again."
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
rm -rf "/Applications/Flare.app" "${HOME:?}/Applications/Flare.app" "${HOME:?}/.flare-app"
if [ "${1:-}" = "--all" ]; then rm -rf "${HOME:?}/.flare"; echo "Flare and all its data are gone."
else echo "Flare is removed. Your data is still in ~/.flare (delete that folder to erase it)."; fi
EOS
  chmod +x "$ROOT/flare" "$ROOT/uninstall"
}

make_app() {         # a normal app you can open from Applications, Spotlight or the Dock
  local dir="/Applications"
  [ -w "$dir" ] || dir="$HOME/Applications"
  local app="$dir/Flare.app"
  if [ -x "$app/Contents/MacOS/Flare" ]; then return; fi   # it only points at ~/.flare-app, so updates don't change it
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  cp "$SRC/mac/flare.icns" "$app/Contents/Resources/flare.icns"
  cat > "$app/Contents/Info.plist" <<'EOS'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Flare</string>
  <key>CFBundleDisplayName</key><string>Flare</string>
  <key>CFBundleIdentifier</key><string>io.github.jpfunnyb.flare</string>
  <key>CFBundleExecutable</key><string>Flare</string>
  <key>CFBundleIconFile</key><string>flare</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSArchitecturePriority</key><array><string>arm64</string><string>x86_64</string></array>
  <key>LSUIElement</key><true/>
</dict></plist>
EOS
  printf '#!/bin/bash\nexec "$HOME/.flare-app/flare"\n' > "$app/Contents/MacOS/Flare"
  chmod +x "$app/Contents/MacOS/Flare"
}

main() {
  [ "$(uname -s)" = "Darwin" ] || fail "This installer is for Mac. Use the Linux or Windows one instead."
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = "1" ]; then      # Apple chip (M1 and newer)
    TARGET="aarch64-apple-darwin"; PY_SHA="608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"
  else                                                                         # Intel
    TARGET="x86_64-apple-darwin"; PY_SHA="c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995"
  fi
  WORK="$(mktemp -d)"
  trap 'rm -rf "${WORK:?}"' EXIT
  mkdir -p "$ROOT"
  find_source; stop_running; install_python; copy_app; write_commands; make_app
  if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "/Applications/Microsoft Edge.app" ]; then
    say "Getting a browser for the bots (you don't have Chrome)..."
    "$ROOT/python/bin/python3" -m playwright install chromium \
      || fail "Couldn't download the browser. Install Google Chrome from google.com/chrome, then run this again."
  fi
  say "Done! Flare is in your Applications folder."
  echo "To open it later: press Command + Space, type Flare, press Return."
  if [ -z "${FLARE_NO_START:-}" ]; then "$ROOT/flare"; fi
}
main
