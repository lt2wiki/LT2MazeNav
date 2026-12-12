"""Settings kept between launches in the per-user folder (settings.json). Each feature registers its own keys and
defaults; only values that differ from the defaults are saved, so a later change of default reaches everyone who
left it alone. Keys a feature no longer registers are kept in the file untouched."""
import json
import threading

from lt2nav.paths import USER

APP_DEFAULTS = {
    "theme": "day",             # day, night, map (the GPS's look), glass (macOS): the app and the overlays
    "stream_visible": True,     # overlays show up in screen sharing / streams (Discord, OBS)
    "check_updates": True,      # ask GitHub for a newer release at launch
    "skip_version": "",         # a release the user chose to skip
    "tab": "",                  # the tab open last
}


class Settings:
    def __init__(self, path=None, defaults=APP_DEFAULTS):
        self.path = path or USER / "settings.json"
        self.lock = threading.Lock()
        self.defaults, self.v = {}, {}
        try:
            self.raw = json.loads(self.path.read_text())
            if not isinstance(self.raw, dict):
                self.raw = {}
        except (OSError, ValueError):
            self.raw = {}
        self.register(defaults)

    def register(self, defaults):
        """Add a feature's keys: the saved value where there is a usable one, else the default."""
        with self.lock:
            for k, d in defaults.items():
                self.defaults[k] = d
                try:
                    self.v[k] = type(d)(self.raw[k]) if k in self.raw else d
                except (TypeError, ValueError):
                    self.v[k] = d

    def __getitem__(self, k):
        return self.v[k]

    def get(self, k, default=None):
        return self.v.get(k, default)

    def __setitem__(self, k, val):
        with self.lock:
            self.v[k] = val
            out = {k2: v2 for k2, v2 in self.raw.items() if k2 not in self.defaults}
            out.update({k2: v2 for k2, v2 in self.v.items() if v2 != self.defaults.get(k2)})
            self.raw = out
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(out, indent=1))
                tmp.replace(self.path)
            except OSError:
                pass

    def toggle(self, k):
        self[k] = not self[k]
        return self[k]
