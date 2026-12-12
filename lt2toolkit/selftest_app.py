"""Self-test of the app shell (called from lt2nav/selftest.py, in every packaged build): the tab strip, settings and
their migration from LT2 Maze Nav, version compare, and the whole update path against a fake release served from
this machine (download, checksum, unpack, and the helper that swaps the new app in and starts it)."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def _tabs(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    from .tabs import TabView
    v = TabView()
    v.resize(900, 600)
    for i, (fid, ic) in enumerate((("gps", "pin"), ("a", "map"), ("b", "download"), ("settings", "settings"))):
        v.add(fid, fid.title(), ic, QLabel(fid))
        v.show()
        qapp.processEvents()
        ws = [b.width() for b in v.buttons.values()]
        room = v.strip.contentsRect().width() - v.row.contentsMargins().left() - v.row.contentsMargins().right()
        assert max(ws) - min(ws) <= 1, f"tabs not equal: {ws}"
        assert abs(sum(ws) + v.row.spacing() * i - room) <= len(ws), f"tabs don't fill the strip: {ws} of {room}"
    assert all(b.toolButtonStyle() == Qt.ToolButtonIconOnly and b.toolTip() for b in v.buttons.values())
    v.show_tab("b")
    assert v.current() == "b"
    v.buttons["settings"].toggle()            # what an accessibility "press" does
    assert v.current() == "settings"
    v.hide()
    print("app: 4 tabs share the width, icons with tooltips", flush=True)


def _settings(tmp):
    from lt2nav.paths import migrate_settings
    from .settings import Settings
    old, new = tmp / "old", tmp / "new"
    old.mkdir()
    (old / "settings.json").write_text(json.dumps({"show_arrows": False, "hud_corner": "bl", "someday": 3}))
    assert migrate_settings(new, old) and not migrate_settings(new, old)
    s = Settings(new / "settings.json")
    s.register({"show_arrows": True, "hud_corner": "tr", "hud_opacity": 0.55})
    assert s["show_arrows"] is False and s["hud_corner"] == "bl" and s["hud_opacity"] == 0.55 and s["check_updates"]
    s["hud_opacity"] = 0.35
    saved = json.loads((new / "settings.json").read_text())
    assert saved == {"show_arrows": False, "hud_corner": "bl", "someday": 3, "hud_opacity": 0.35}, saved
    from .version import newer, parse
    assert parse("v0.6.1") == (0, 6, 1) and parse("dev") is None
    assert newer("0.6.1", "0.6.0") and newer("v0.10.0", "0.9.9") and not newer("0.6.0", "0.6") and not newer("1.0", "dev")
    print("app: settings carried over from LT2 Maze Nav, versions compare", flush=True)


def _fake_app(where, version):
    """A stand-in for an installed / released app at `where` (a .app bundle on macOS, a folder elsewhere)."""
    if sys.platform == "darwin":
        (where / "Contents" / "MacOS").mkdir(parents=True)
        (where / "Contents" / "MacOS" / "LT2Toolkit").write_text(version)
        return where / "Contents" / "MacOS" / "LT2Toolkit"
    where.mkdir(parents=True)
    (where / "version.txt").write_text(version)
    return where / "version.txt"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def _updates(tmp):
    from . import updater
    suffix = updater.platform_suffix() or {"darwin": "macOS-arm64.dmg", "win32": "Windows-x64.zip"}.get(
        sys.platform, "Linux-x64.tar.xz")
    rel_dir = tmp / "release"
    rel_dir.mkdir()
    name = f"{updater.STEM}-9.9.9-{suffix}"
    src = tmp / "build"
    if sys.platform == "darwin":
        _fake_app(src / updater.MAC_APP, "9.9.9")
        for attempt in range(4):              # hdiutil now and then fails with "resource busy"
            r = subprocess.run(["hdiutil", "create", "-quiet", "-volname", "LT2 Toolkit", "-srcfolder", str(src),
                                "-format", "UDZO", "-ov", str(rel_dir / name)], capture_output=True, text=True)
            if r.returncode == 0:
                break
            time.sleep(2)
        else:
            raise AssertionError(f"hdiutil create failed: {r.stderr.strip()}")
    elif suffix.endswith(".zip"):
        _fake_app(src / updater.STEM, "9.9.9")
        (src / updater.STEM / "ok.cmd").write_text('@echo ok> "%~dp0started.txt"\r\n')
        shutil.make_archive(str(rel_dir / name[:-4]), "zip", src)
    else:
        _fake_app(src / updater.STEM, "9.9.9")
        import tarfile
        with tarfile.open(rel_dir / name, "w:xz") as t:
            t.add(src / updater.STEM, arcname=updater.STEM)
    (rel_dir / "SHA256SUMS.txt").write_text(f"{updater.sha256(rel_dir / name)}  {name}\n")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a, **k: _Quiet(*a, directory=str(rel_dir), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    (rel_dir / "latest.json").write_text(json.dumps({
        "tag_name": "v9.9.9", "draft": False, "prerelease": False, "body": "notes", "html_url": base,
        "assets": [{"name": name, "browser_download_url": f"{base}/{name}", "size": (rel_dir / name).stat().st_size},
                   {"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/SHA256SUMS.txt", "size": 1}]}))
    api = f"{base}/latest.json"
    try:
        assert updater.check("9.9.9", api, suffix) is None and updater.check("dev", api, suffix) is None
        r = updater.check("0.6.0", api, suffix)
        assert r is not None and r.version == "9.9.9", r
        # the installed app, and an update over it
        inst = tmp / "install"
        target = inst / (updater.MAC_APP if sys.platform == "darwin" else updater.STEM)
        marker = _fake_app(target, "0.6.0")
        work = tmp / "work"
        done = []
        new = updater.stage(r, target, progress=lambda d, t: done.append(d), workdir=work)
        assert done and new.exists() and target.exists(), new
        # a tampered download is refused
        (rel_dir / "SHA256SUMS.txt").write_text(f"{'0' * 64}  {name}\n")
        try:
            updater.stage(r, target, workdir=tmp / "work2")
            raise AssertionError("a download with the wrong checksum was installed")
        except updater.UpdateError:
            pass
        # the swap: the "running app" is a process that has already exited
        p = subprocess.Popen([sys.executable, "-c", "pass"] if not getattr(sys, "frozen", False) else
                             (["cmd", "/c", "exit"] if sys.platform == "win32" else ["true"]))
        p.wait()
        started = inst / "started.txt"
        if sys.platform == "win32":
            relaunch = "ok.cmd"
            started = target / "started.txt"
        else:
            relaunch = ["/bin/sh", "-c", f'echo ok > "{started}"']
        updater.restart_into(new, target, pid=p.pid, relaunch=relaunch, workdir=work)
        t0 = time.time()
        while time.time() - t0 < 30 and not started.exists():
            time.sleep(0.2)
        assert started.exists(), "the update helper didn't start the new app"
        assert marker.read_text() == "9.9.9", "the new app isn't in place"
        assert not (inst / f".{target.name}.old").exists() and not new.exists(), list(inst.iterdir())
    finally:
        srv.shutdown()
    print(f"app: update {suffix} downloaded, checked, unpacked and swapped in", flush=True)


def _themes(qapp, tmp):
    """Both tabs built and restyled in every theme; the GPS switch turns the feature off and on."""
    import argparse
    from lt2nav import hudtheme
    from .feature import Context
    from .features.gps import GPS
    from .features.settings import SettingsFeature
    from .settings import Settings
    from .ui import T, apply_theme
    s = Settings(tmp / "themes.json")
    ctx = Context(s, "dev", lambda *a: None, lambda *a: None, lambda *a: None, lambda *a: None, argparse.Namespace(),
                  set_theme=lambda n: (s.__setitem__("theme", n), apply_theme(qapp, n)))
    gps, st = GPS(ctx), SettingsFeature(ctx)
    pages = [gps.page(), st.page()]
    for name in hudtheme.THEMES:
        ctx.set_theme(name)
        for pg in pages:
            pg.resize(860, 600)
            pg.grab()
        assert T["name"] == (name if name != "glass" or sys.platform == "darwin" else "day")
        assert hudtheme.palette(s)["text"]
    gps.sw.click()
    assert not s["gps_enabled"] and gps.nav.paused and not gps.live.isVisibleTo(pages[0])
    gps.sw.click()
    assert s["gps_enabled"] and not gps.nav.paused
    apply_theme(qapp, "day")
    print("app: tabs drawn in every theme, GPS switch works", flush=True)


def run(qapp):
    tmp = Path(tempfile.mkdtemp(prefix="lt2toolkit-selftest-"))
    try:
        _tabs(qapp)
        _themes(qapp, tmp)
        _settings(tmp)
        _updates(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    os.environ.pop("LT2_UPDATE_API", None)
