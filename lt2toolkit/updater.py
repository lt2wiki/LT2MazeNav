"""In-app updates from the GitHub releases.

check()   asks GitHub's API for the latest release (one HTTPS request, no account, nothing about the user sent beyond
          what any web request carries) and returns it if it's newer than this build and has a file for this platform.
stage()   downloads that file into the user folder, checks it against the release's SHA256SUMS.txt and unpacks the
          new app next to the installed one.
restart_into()  starts a small helper (sh / cmd) that waits for this process to exit, swaps the new app in for the
          old one and starts it; the caller then quits.

Release files: LT2Toolkit-<version>-macOS-arm64.dmg ("LT2 Toolkit.app" inside), -Windows-x64.zip and
-Linux-x64.tar.xz (a "LT2Toolkit" folder inside). Builds run from source are never updated.
LT2_UPDATE_API overrides the API address (tests, trying a release locally).
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from lt2nav.paths import FROZEN, USER

from .version import VERSION, newer

REPO = "lt2wiki/LT2Toolkit"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
STEM = "LT2Toolkit"
MAC_APP = "LT2 Toolkit.app"
UPDATES = USER / "updates"


class UpdateError(Exception):
    """Something the user should be told, in words they can act on."""


class Release:
    def __init__(self, version, notes, page, asset_name, asset_url, size, sums_url):
        self.version, self.notes, self.page = version, notes, page
        self.asset_name, self.asset_url, self.size, self.sums_url = asset_name, asset_url, size, sums_url

    def __repr__(self):
        return f"Release({self.version}, {self.asset_name})"


def platform_suffix(system=None, machine=None):
    """The end of this platform's release file name, or None if there's no build for it."""
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    if system == "darwin":
        return "macOS-arm64.dmg" if machine in ("arm64", "aarch64") else None
    if system == "win32":
        return "Windows-x64.zip" if machine in ("amd64", "x86_64") else None
    if system.startswith("linux"):
        return "Linux-x64.tar.xz" if machine in ("x86_64", "amd64") else None
    return None


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": f"{STEM}/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except OSError as e:
        raise UpdateError(f"Couldn't reach GitHub ({getattr(e, 'reason', e)})") from e


def latest(api=None, suffix=None):
    """The latest published release with a file for this platform (a Release), or None if it has none."""
    try:
        d = json.loads(_get(api or os.environ.get("LT2_UPDATE_API") or API))
    except ValueError as e:
        raise UpdateError("GitHub sent something unexpected") from e
    if d.get("draft") or d.get("prerelease"):
        return None
    tag = str(d.get("tag_name", ""))
    ver = tag.lstrip("vV")
    suffix = suffix or platform_suffix()
    assets = {a.get("name"): a for a in d.get("assets", [])}
    a = assets.get(f"{STEM}-{ver}-{suffix}") if suffix else None
    sums = assets.get("SHA256SUMS.txt")
    if a is None or sums is None:
        return None
    return Release(ver, d.get("body") or "", d.get("html_url") or RELEASES_PAGE, a["name"],
                   a["browser_download_url"], int(a.get("size") or 0), sums["browser_download_url"])


def check(current=VERSION, api=None, suffix=None):
    """A newer release for this platform, or None (also None when running from source: there's nothing to compare)."""
    r = latest(api, suffix)
    if r is None or not newer(r.version, current):
        return None
    return r


def parse_sums(text):
    """SHA256SUMS.txt ("<hex>  <name>" lines) -> {name: hex}."""
    out = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            out[parts[-1].lstrip("*")] = parts[0].lower()
    return out


def download(url, dest, progress=None, cancel=None, timeout=30):
    """Download url to dest (a .part file renamed when complete). progress(done, total); cancel() -> stop."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"{STEM}/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel is not None and cancel():
                    raise UpdateError("Cancelled")
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"The download failed ({getattr(e, 'reason', e)})") from e
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    return dest


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def install_target(executable=None):
    """What an update replaces: the .app bundle (macOS) or the app's folder (Windows / Linux). None from source."""
    if not FROZEN and executable is None:
        return None
    exe = Path(executable or sys.executable).resolve()
    if sys.platform == "darwin":
        app = exe.parents[2]
        return app if app.suffix == ".app" else None
    return exe.parent


def check_writable(target):
    if sys.platform == "darwin" and "/AppTranslocation/" in str(target):
        raise UpdateError("macOS is running the app from a temporary copy. Move LT2 Toolkit into your "
                          "Applications folder, open it from there, then update.")
    if not os.access(target.parent, os.W_OK) or not os.access(target, os.W_OK):
        raise UpdateError(f"No permission to replace the app in {target.parent}. Download the new version from "
                          "the releases page instead.")


def stage(rel, target, progress=None, cancel=None, workdir=None):
    """Download and check rel's file, unpack the new app beside target. Returns the unpacked app's path."""
    check_writable(target)
    work = Path(workdir or UPDATES)
    work.mkdir(parents=True, exist_ok=True)
    sums = parse_sums(_get(rel.sums_url).decode("utf-8", "replace"))
    want = sums.get(rel.asset_name)
    if not want:
        raise UpdateError("The release has no checksum for this file; not installing it.")
    f = download(rel.asset_url, work / rel.asset_name, progress, cancel)
    if sha256(f) != want:
        f.unlink(missing_ok=True)
        raise UpdateError("The download doesn't match the release's checksum; not installing it. Try again later.")
    new = target.parent / f".{target.name}.new"
    if new.exists():
        shutil.rmtree(new, ignore_errors=True)
    try:
        if rel.asset_name.endswith(".dmg"):
            _unpack_dmg(f, new)
        elif rel.asset_name.endswith(".zip"):
            _unpack_folder(f, new, "zip")
        elif rel.asset_name.endswith(".tar.xz"):
            _unpack_folder(f, new, "tar")
        else:
            raise UpdateError(f"Don't know how to unpack {rel.asset_name}")
    except (OSError, subprocess.CalledProcessError) as e:
        shutil.rmtree(new, ignore_errors=True)
        raise UpdateError(f"Couldn't unpack the update ({e})") from e
    f.unlink(missing_ok=True)
    return new


def _unpack_dmg(dmg, new):
    mnt = Path(tempfile.mkdtemp(prefix="lt2toolkit-update-"))
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mnt), str(dmg)],
                   check=True, capture_output=True)
    try:
        apps = sorted(mnt.glob("*.app"))
        if not apps:
            raise UpdateError("The disk image has no app in it")
        subprocess.run(["ditto", str(apps[0]), str(new)], check=True, capture_output=True)
    finally:
        subprocess.run(["hdiutil", "detach", str(mnt), "-quiet"], capture_output=True)
        shutil.rmtree(mnt, ignore_errors=True)


def _unpack_folder(archive, new, kind):
    tmp = Path(tempfile.mkdtemp(prefix=".lt2toolkit-unpack-", dir=new.parent))
    try:
        if kind == "zip":
            import zipfile
            with zipfile.ZipFile(archive) as z:
                z.extractall(tmp)
        else:
            import tarfile
            with tarfile.open(archive, "r:xz") as t:
                t.extractall(tmp, filter="data")
        tops = [p for p in tmp.iterdir() if p.is_dir()]
        if len(tops) != 1:
            raise UpdateError("The archive isn't laid out as expected")
        tops[0].replace(new)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_SH = r'''#!/bin/sh
# LT2 Toolkit update: wait for the app to quit, put the new version in its place, start it.
pid="$1"; new="$2"; target="$3"; old="$4"; shift 4
i=0
while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 600 ]; do sleep 0.1; i=$((i + 1)); done
rm -rf "$old"
if mv "$target" "$old"; then
  if mv "$new" "$target"; then rm -rf "$old"; else mv "$old" "$target"; fi
fi
"$@" >/dev/null 2>&1 &
'''

_CMD = r'''@echo off
rem LT2 Toolkit update: wait for the app to quit, put the new version in its place, start it.
set "PID=%~1"
set "NEW=%~2"
set "TARGET=%~3"
set "OLD=%~4"
set "EXE=%~5"
set /a N=0
:wait
tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul
if errorlevel 1 goto swap
set /a N+=1
if %N% GEQ 120 goto swap
ping -n 2 127.0.0.1 >nul
goto wait
:swap
if exist "%OLD%" rmdir /s /q "%OLD%"
move "%TARGET%" "%OLD%" >nul || goto launch
move "%NEW%" "%TARGET%" >nul || move "%OLD%" "%TARGET%" >nul
:launch
start "" "%TARGET%\%EXE%"
if exist "%OLD%" rmdir /s /q "%OLD%"
'''


def restart_into(new, target, pid=None, relaunch=None, workdir=None):
    """Start the helper that swaps new in for target once process pid (default: this one) has exited and starts
    the new app (relaunch: the command, for tests; on Windows, the executable's name inside the folder)."""
    pid = pid or os.getpid()
    work = Path(workdir or UPDATES)
    work.mkdir(parents=True, exist_ok=True)
    old = target.parent / f".{target.name}.old"
    if sys.platform == "win32":
        script = work / "update.cmd"
        script.write_text(_CMD.replace("\n", "\r\n"))
        exe = relaunch or (Path(sys.executable).name if FROZEN else f"{STEM}.exe")
        flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        return subprocess.Popen(["cmd", "/c", str(script), str(pid), str(new), str(target), str(old), exe],
                                creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True)
    script = work / "update.sh"
    script.write_text(_SH)
    if relaunch is None:
        relaunch = ["open", str(target)] if sys.platform == "darwin" else [str(target / STEM)]
    return subprocess.Popen(["/bin/sh", str(script), str(pid), str(new), str(target), str(old), *relaunch],
                            start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True)
