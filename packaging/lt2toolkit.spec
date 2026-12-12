# PyInstaller spec for the release builds:  pyinstaller packaging/lt2toolkit.spec
# macOS -> dist/LT2 Toolkit.app      Windows / Linux -> dist/LT2Toolkit/ (folder with the LT2Toolkit executable)
import os
import sys
from pathlib import Path


ROOT = Path(SPECPATH).parent
VERSION = os.environ.get("LT2_VERSION", "0.0.0")
mac, win = sys.platform == "darwin", sys.platform == "win32"

datas = [
    (str(ROOT / "data" / "maze_parts.json"), "data"),
    (str(ROOT / "data" / "world_parts.json"), "data"),     # 3D model of Lumberland (camera tracking)
    (str(ROOT / "data" / "world_meta.json"), "data"),
    (str(ROOT / "data" / "world_layers.npz"), "data"),     # every drivable floor (routing outside the maze)
    (str(ROOT / "data" / "world_gates.json"), "data"),     # dynamite boulders, the ferry's route
    (str(ROOT / "data" / "world_access.json"), "data"),    # toll bridge, gates, ledges, the Rock Bridge
    (str(ROOT / "data" / "world_places.json"), "data"),    # destinations (wiki interactive map markers)
    (str(ROOT / "data" / "worldmap.jpg"), "data"),         # HUD map (Lumber Tycoon 2 Wiki, CC BY-SA)
    (str(ROOT / "lt2nav" / "statsfont.npz"), "lt2nav"),       # glyphs for reading Roblox's debug stats panel
    (str(ROOT / "tests" / "data" / "stats_streaming_8px.npz"), "tests/data"),   # recorded stats panel for --selftest
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "packaging" / "THIRD_PARTY_NOTICES.md"), "."),
]
# the app version, read by lt2toolkit/version.py (in-app updates compare it with the latest release)
_vf = Path(workpath) / "VERSION"
_vf.parent.mkdir(parents=True, exist_ok=True)
_vf.write_text(VERSION)
datas.append((str(_vf), "."))
app_mods = ["lt2toolkit.app", "lt2toolkit.features.gps", "lt2toolkit.features.settings", "lt2toolkit.selftest_app",
            "lt2nav.controller", "lt2nav.qt_overlay", "PySide6.QtSvg"]
if mac:
    hidden = app_mods + ["lt2nav.backends.mac", "lt2nav.mac_overlay"]
    excludes = ["lt2nav.backends.win", "lt2nav.backends.x11"]
elif win:
    hidden = app_mods + ["lt2nav.backends.win", "windows_capture"]
    excludes = ["objc", "AppKit", "Quartz", "lt2nav.mac_overlay", "lt2nav.backends.mac", "lt2nav.backends.x11"]
else:
    hidden = app_mods + ["lt2nav.backends.x11", "Xlib.ext.xtest"]
    excludes = ["objc", "AppKit", "Quartz", "lt2nav.mac_overlay", "lt2nav.backends.mac", "lt2nav.backends.win"]
# The app is numpy/SciPy only (image work in lt2nav/imgops.py): PyTorch, OpenCV & co. (tools only) must not sneak in.
excludes += ["torch", "torchvision", "sympy", "safetensors", "onnx", "onnxruntime", "PIL", "cv2", "tkinter", "matplotlib", "IPython", "pytest", "pandas"]
# SciPy: only sparse (+ csgraph), spatial (cKDTree), ndimage and what they import are used. scipy.signal is not
# (lt2nav/imgops.correlate_valid does its FFT correlation in numpy): it would bring optimize, interpolate, stats & co.
excludes += ["scipy." + m for m in ("signal", "optimize", "interpolate", "integrate", "stats", "fft", "io", "odr",
                                    "cluster", "datasets", "differentiate", "misc", "fftpack")]
excludes += ["scipy.special.cython_special", "scipy.linalg.interpolative", "scipy.linalg._decomp_interpolative"]
# Qt: Widgets, Gui, Core and Svg are used; nothing of Qt's networking or D-Bus Python modules.
excludes += ["PySide6.QtNetwork", "PySide6.QtDBus"]

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)

# Linux: system libraries PyInstaller copies only for Qt plugins the app leaves out (the GTK theme, the desktop portal,
# networking, Wayland / EGL). CI checks with ldd that nothing left in the build misses a library.
LINUX_UNUSED = ("libgtk-3", "libgdk-3", "libgdk_pixbuf", "libatk-1", "libatk-bridge", "libatspi", "libpango",
                "libcairo", "libepoxy", "libpixman", "libfribidi", "libthai", "libdatrie", "libgio-2", "libgmodule",
                "libmount", "libblkid", "libselinux", "libgssapi", "libkrb5", "libk5crypto", "libcom_err",
                "libkeyutils", "libxcomposite", "libxdamage", "libxinerama", "libxi.", "libxcursor", "libxrandr",
                "libqt6waylandclient", "libqt6wlshell", "libqt6eglfs", "libqt6network")


def _keep(dest):
    """Leave out what PyInstaller's Qt hooks collect but the app never loads."""
    d = dest.replace("\\", "/")
    low = d.lower()
    if "/translations/" in low and "pyside6" in low:                   # Qt's own UI translations (the app is English)
        return False
    if "qtnetwork" in low or "qt6network" in low:
        return False
    if "qtdbus.abi3" in low or "qtdbus.pyd" in low:                      # the Python module (QtGui links the library)
        return False
    base = low.rsplit("/", 1)[-1]
    if win and base in ("opengl32sw.dll",                                  # software OpenGL: the app draws no OpenGL
                        "libcrypto-3-x64.dll", "libssl-3-x64.dll"):        # Qt's OpenSSL (Python's own stays: updates)
        return False
    if not mac and not win and base.startswith(LINUX_UNUSED):
        return False
    if "/plugins/" in low:
        kind, _, name = low.split("/plugins/", 1)[1].partition("/")
        if kind in ("tls", "networkinformation", "generic", "styles", "iconengines", "platformthemes",
                    "egldeviceintegrations", "wayland-decoration-client", "wayland-graphics-integration-client",
                    "wayland-shell-integration"):
            return False
        if kind == "imageformats" and not any(k in name for k in ("qsvg", "qjpeg")):   # SVG (the ticks), JPEG
            return False
        if kind == "platforms" and not any(k in name for k in ("qcocoa", "qwindows", "qxcb", "qoffscreen")):
            return False
    return True


a.binaries = [t for t in a.binaries if _keep(t[0])]
if not mac and not win:
    # Python's own shared library and extension modules come with their debug symbols (libpython alone: 30 MB).
    # Strip just those (not the wheels' libraries: stripping breaks auditwheel-patched ones, such as OpenBLAS).
    import shutil
    import subprocess
    _stripped = Path(workpath) / "stripped"
    _stripped.mkdir(parents=True, exist_ok=True)
    _bins = []
    for dest, src, kind in a.binaries:
        d = dest.replace("\\", "/")
        if d.startswith("libpython") or d.startswith("python3.") and "/lib-dynload/" in d:
            out = _stripped / d.replace("/", "__")
            shutil.copy2(src, out)
            if subprocess.run(["strip", "--strip-debug", str(out)]).returncode == 0:
                src = str(out)
        _bins.append((dest, src, kind))
    a.binaries = _bins
a.datas = [t for t in a.datas if _keep(t[0])]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="LT2Toolkit",
    console=False,
    strip=False,                     # stripping breaks auditwheel-patched wheel libraries (SciPy's OpenBLAS)
    upx=False,
    target_arch=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LT2Toolkit")
if mac:
    app = BUNDLE(
        coll,
        name="LT2 Toolkit.app",
        bundle_identifier="io.github.lt2wiki.lt2toolkit",
        version=VERSION,
        info_plist={
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.3",          # ScreenCaptureKit
        },
    )
