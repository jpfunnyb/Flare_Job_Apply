"""Start Flare: python -m jobops  (add --no-window to skip opening the app window)."""
import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

from . import __version__, paths
from .db import DB
from .engine import Bus, Engine
from .server import App, serve


def open_window(url):
    """Open the dashboard in its own app-style window (Edge or Chrome), else the default browser."""
    candidates = []
    if os.name == "nt":
        pf = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for base in pf:
            if base:
                candidates += [os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                               os.path.join(base, r"Google\Chrome\Application\chrome.exe")]
    else:
        candidates += [shutil.which(x) or "" for x in ("google-chrome", "chromium", "microsoft-edge", "chrome")]
        if sys.platform == "darwin":
            for base in ("/Applications", os.path.expanduser("~/Applications")):
                candidates += [f"{base}/Google Chrome.app/Contents/MacOS/Google Chrome",
                               f"{base}/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    profile = paths.sub("window")
    for exe in candidates:
        if exe and os.path.exists(exe):
            try:
                p = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,920",
                                  "--no-first-run", "--no-default-browser-check"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return p
            except Exception:
                continue
    webbrowser.open(url)


def watch_windows(engine, closed, grace=15):
    """Closing the Flare window closes Flare: the bots stop and their browsers shut. A reload is fine (it
    reconnects within a second or two); only a window that stays closed for `grace` seconds counts."""
    seen, gone = False, None
    while not closed.is_set():
        if engine.streams:
            seen, gone = True, None
        elif seen:
            gone = gone or time.time()
            if time.time() - gone > grace:
                print("The Flare window was closed: stopping the bots and quitting.")
                closed.set()
                return
        time.sleep(1)


def main():
    if sys.stdout is None or sys.stderr is None:      # started without a console (desktop shortcut)
        log = open(paths.home() / "flare.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    ap = argparse.ArgumentParser(prog="jobops")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-window", action="store_true")
    args = ap.parse_args()

    # already running? just bring up another window onto it
    import json, urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{args.port}/ping", timeout=1.5) as r:
            if json.loads(r.read()).get("app") == "jobops":
                if not args.no_window:
                    open_window(f"http://127.0.0.1:{args.port}/")
                print("Flare is already running; opened its window.")
                return 0
    except Exception:
        pass

    db = DB()
    bus = Bus()
    engine = Engine(db, bus)
    app = App(db, engine, bus)
    srv, port = serve(app, args.port)
    engine.port = port
    url = f"http://127.0.0.1:{port}/"
    print(f"Flare {__version__} running at {url}")
    print(f"Your data folder: {paths.home()}")
    print("Close this window (or press Ctrl+C) to quit.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    closed = threading.Event()
    window = None
    if os.name != "nt":        # Mac / Linux: log out, shut down or an update asks nicely first, so close the bots' browsers
        import signal
        signal.signal(signal.SIGTERM, lambda *_: closed.set())
    if not args.no_window:
        window = open_window(url)
        threading.Thread(target=watch_windows, args=(engine, closed), daemon=True).start()
    try:
        while not closed.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print("Shutting down…")
        engine.stop()
        engine._wait_closed(30)      # let every bot close its browser before Flare exits
        srv.shutdown()
        if window and sys.platform == "darwin" and window.poll() is None:
            window.terminate()       # on a Mac, closing a window leaves its Chrome running in the Dock
        if os.name != "nt":
            sys.stdout.flush()
            os._exit(0)              # everything is closed; skip Python's own teardown, which can crash on browser threads


if __name__ == "__main__":
    sys.exit(main())
