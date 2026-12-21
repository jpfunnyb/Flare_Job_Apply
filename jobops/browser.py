"""Starting browsers for the bots."""
import os
import shutil
import sys

ARGS = ["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check"]
# Playwright adds --no-sandbox and --enable-automation by default. On Windows and Mac Chrome's sandbox works
# fine, so keep it on (that also removes Chrome's "unsupported command-line flag" warning bar).
SAFE = {} if sys.platform.startswith("linux") else {"chromium_sandbox": True}
HIDE = ["--enable-automation", "--no-sandbox"]


def _exe():
    p = os.environ.get("JOBOPS_CHROME")
    return p if p and os.path.exists(p) else None


def launch_browser(pw, headless=True):
    """A plain browser (fresh profile per context)."""
    exe = _exe()
    args = ARGS + (["--no-sandbox"] if sys.platform.startswith("linux") else [])
    base = dict(headless=headless, args=args, ignore_default_args=HIDE if SAFE else ["--enable-automation"], **SAFE)
    if exe:
        return pw.chromium.launch(executable_path=exe, **base)
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return pw.chromium.launch(**base, **kw)
        except Exception:
            continue
    raise RuntimeError("No browser found. Run the installer again (it downloads one).")


def launch_profile(pw, profile_dir, headless=False):
    """A browser that remembers sign-ins (used for LinkedIn)."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    for lock in ("lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket"):
        try:
            (profile_dir / lock).unlink()
        except Exception:
            pass
    exe = _exe()
    args = ARGS + (["--no-sandbox"] if sys.platform.startswith("linux") else [])
    opts = dict(headless=headless, args=args, viewport={"width": 1280, "height": 860},
                ignore_default_args=HIDE if SAFE else ["--enable-automation"], **SAFE)
    if exe:
        return pw.chromium.launch_persistent_context(str(profile_dir), executable_path=exe, **opts)
    last = None
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return pw.chromium.launch_persistent_context(str(profile_dir), **opts, **kw)
        except Exception as e:
            last = e
    raise RuntimeError(f"Couldn't open the signed-in browser. Close other Flare windows and try again. ({last})")


def has_chrome():
    return bool(shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("msedge"))
