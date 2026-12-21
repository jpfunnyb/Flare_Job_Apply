"""Where Flare keeps its data. Nothing here is ever uploaded."""
import os
import shutil
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent


_HOME = None


def home() -> Path:
    global _HOME
    if _HOME is None:
        h = os.environ.get("FLARE_HOME") or os.environ.get("JOBOPS_HOME")
        if h:
            p = Path(h)
        elif os.name == "nt":
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
            p = _move_old(base / "JobOps" / "data", base / "Flare" / "data")
        else:
            p = _move_old(Path.home() / ".jobops", Path.home() / ".flare")
        p.mkdir(parents=True, exist_ok=True)
        _HOME = p
    return _HOME


def _move_old(old: Path, new: Path) -> Path:
    """Flare used to be called JobOps. Bring the old data folder along the first time."""
    if new.exists() or not old.exists():
        return new
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
        return new
    except OSError:
        return old          # something still has it open: keep using it where it is


def sub(name: str) -> Path:
    p = home() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return home() / "jobops.db"


def resumes() -> Path:      # the master resume you uploaded
    return sub("resume")


def tailored() -> Path:     # one PDF per application
    return sub("tailored")


def shots() -> Path:        # proof-of-submit screenshots
    return sub("screenshots")


def debug() -> Path:        # pages saved when a form gets stuck
    return sub("debug")


def browser_profile(name: str = "main") -> Path:
    return sub("browser") / name
