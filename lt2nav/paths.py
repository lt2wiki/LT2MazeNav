"""Where things live.

RES   read-only resources (data/, bundled models). In a source checkout this is the project folder; in a packaged
      build (PyInstaller) it is the bundle's resource folder, which must not be written to.
USER  writable per-user folder: settings, nav-graph cache, debug logs, downloaded updates.
      Source checkout: the project folder (as before). Packaged build:
        macOS    ~/Library/Application Support/LT2 Toolkit
        Windows  %LOCALAPPDATA%\\LT2 Toolkit
        Linux    $XDG_DATA_HOME/lt2-toolkit  (default ~/.local/share/lt2-toolkit)
      (before 0.6 the app was "LT2 Maze Nav": its settings.json is copied over once). LT2_USER_DIR overrides it.
"""
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
SRC = Path(__file__).resolve().parent.parent
RES = Path(getattr(sys, "_MEIPASS", SRC)) if FROZEN else SRC


def _app_dir(name, linux_name):
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / name
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / name
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / linux_name


def _user_dir():
    env = os.environ.get("LT2_USER_DIR")
    if env:
        return Path(env).expanduser()
    if not FROZEN:
        return SRC
    return _app_dir("LT2 Toolkit", "lt2-toolkit")


def migrate_settings(user, old):
    """Copy settings.json from the old app's folder once (the caches rebuild by themselves)."""
    new_f, old_f = user / "settings.json", old / "settings.json"
    if new_f.exists() or not old_f.is_file():
        return False
    try:
        user.mkdir(parents=True, exist_ok=True)
        new_f.write_bytes(old_f.read_bytes())
        return True
    except OSError:
        return False


USER = _user_dir()
if FROZEN and not os.environ.get("LT2_USER_DIR"):
    migrate_settings(USER, _app_dir("LT2 Maze Nav", "lt2-maze-nav"))
CACHE = USER / "data" / "cache"
LOGS = USER / "logs"
USER_MODELS = USER / "models"


def model_search_dirs():
    """Downloaded models first, then any shipped with the build / checkout."""
    out = [USER_MODELS]
    if RES / "models" != USER_MODELS:
        out.append(RES / "models")
    return out
