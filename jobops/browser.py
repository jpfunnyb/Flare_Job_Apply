"""Starting browsers for the bots."""
import os
import shutil
import sys

ARGS = ["--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble", "--hide-crash-restore-bubble"]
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
    _no_restore(profile_dir)
    exe = _exe()
    args = ARGS + (["--no-sandbox"] if sys.platform.startswith("linux") else [])
    opts = dict(headless=headless, args=args, viewport={"width": 1280, "height": 860},
                ignore_default_args=HIDE if SAFE else ["--enable-automation"], **SAFE)
    if exe:
        return prep(pw.chromium.launch_persistent_context(str(profile_dir), executable_path=exe, **opts))
    last = None
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return prep(pw.chromium.launch_persistent_context(str(profile_dir), **opts, **kw))
        except Exception as e:
            last = e
    raise RuntimeError(f"Couldn't open the signed-in browser. Close other Flare windows and try again. ({last})")


# Same effect as Chrome's old AutomationControlled switch (which Chrome now shows a warning bar for).
QUIET = "Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => undefined, configurable: true });"


def prep(ctx):
    """Apply to every browser context the bots use."""
    try:
        ctx.add_init_script(QUIET)
    except Exception:
        pass
    return ctx


def _no_restore(profile_dir):
    """Stop Chrome from reopening last time's tabs in the bot's signed-in window."""
    import json
    pref = profile_dir / "Default" / "Preferences"
    try:
        d = json.loads(pref.read_text(encoding="utf-8")) if pref.exists() else {}
        d.setdefault("profile", {}).update({"exit_type": "Normal", "exited_cleanly": True})
        d.setdefault("session", {})["restore_on_startup"] = 5      # open a blank page, not the old tabs
        pref.parent.mkdir(parents=True, exist_ok=True)
        pref.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass
    for f in ("Current Session", "Current Tabs", "Last Session", "Last Tabs"):
        try:
            (profile_dir / "Default" / f).unlink()
        except Exception:
            pass
    try:
        for f in (profile_dir / "Default" / "Sessions").glob("*"):
            f.unlink()
    except Exception:
        pass


def has_chrome():
    return bool(shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("msedge"))
