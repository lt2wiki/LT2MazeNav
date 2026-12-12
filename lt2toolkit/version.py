"""The app's version: the VERSION file a release build carries (packaging/lt2toolkit.spec writes it from
LT2_VERSION), or "dev" when running from source. Source checkouts are never updated in-app."""
from lt2nav.paths import FROZEN, RES


def _read():
    try:
        v = (RES / "VERSION").read_text().strip()
        return v or "dev"
    except OSError:
        return "dev"


VERSION = _read() if FROZEN else "dev"


def parse(v):
    """'v0.6.1' / '0.6.1' -> (0, 6, 1); None for anything that isn't plain numbers (dev, 1.0-rc1)."""
    v = str(v).strip().lstrip("vV")
    parts = v.split(".")
    if not parts or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def newer(a, b):
    """Is version a newer than b? False when either isn't a release version."""
    pa, pb = parse(a), parse(b)
    if pa is None or pb is None:
        return False
    n = max(len(pa), len(pb))
    return pa + (0,) * (n - len(pa)) > pb + (0,) * (n - len(pb))
