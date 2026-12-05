"""Build the downloadable installer: dist/Projection-Setup-<version>.exe.

Needs a working setup (setup.cmd), Inno Setup 6, and:
    .venv/Scripts/pip install pyinstaller
Then:
    .venv/Scripts/python tools/package.py

The app is frozen with PyInstaller. Only the parts of runtime/ that the engine
uses are copied beside it, in the same layout, so the app finds them unchanged.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import VERSION  # noqa: E402

UCRT = ROOT / "runtime" / "ucrt64"
BUILD = ROOT / "build"
STAGE = BUILD / "stage"
DIST = ROOT / "dist"

# GStreamer plugins (libgst<name>.dll).
PLUGINS = """
    coreelements app playback typefindfunctions autodetect libav
    videoparsersbad audioparsers videoconvertscale videofilter videocrop
    imagefreeze pango jpeg png rtp isomp4
    audioconvert audioresample volume level wasapi2 wasapi directsound
    d3d d3d11 d3d12 nvcodec
    hls adaptivedemux2 soup mpegtsdemux id3demux icydemux
""".split()
PROGRAMS = ["bin/uxplay.exe", "bin/gst-device-monitor-1.0.exe",
            "bin/gst-inspect-1.0.exe", "bin/gst-launch-1.0.exe",
            "libexec/gstreamer-1.0/gst-plugin-scanner.exe"]
# Loaded by name while running, so they do not show up as imports.
EXTRA = ["bin/libsoup-3.0-0.dll", "lib/gio/modules/libgiognutls.dll",
         "etc/ssl/certs/ca-bundle.crt"]


def imports_of(path: Path) -> list:
    out = subprocess.run([str(UCRT / "bin" / "objdump.exe"), "-p", str(path)],
                         capture_output=True, check=True).stdout.decode("latin-1")
    return re.findall(r"DLL Name: (\S+)", out)


def runtime_files() -> list:
    """The programs and plugins, plus every runtime DLL they depend on."""
    todo = [UCRT / name for name in PROGRAMS + EXTRA]
    todo += [UCRT / "lib" / "gstreamer-1.0" / f"libgst{name}.dll" for name in PLUGINS]
    found = set()
    while todo:
        path = todo.pop()
        if path in found:
            continue
        if not path.exists():
            sys.exit(f"Missing from the runtime: {path}")
        found.add(path)
        if path.suffix in (".dll", ".exe"):
            # Anything not in the runtime belongs to Windows.
            todo += [UCRT / "bin" / name for name in imports_of(path)
                     if (UCRT / "bin" / name).exists()]
    return sorted(found)


def freeze() -> Path:
    work = BUILD / "pyinstaller"
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
         "--onedir", "--windowed", "--name", "Projection",
         "--icon", str(ROOT / "assets" / "icon.ico"),
         "--hidden-import", "pystray._win32",
         "--collect-all", "webview", "--exclude-module", "tkinter",
         "--paths", str(ROOT),
         "--distpath", str(work / "dist"), "--workpath", str(work / "work"),
         "--specpath", str(work), str(ROOT / "run.pyw")], check=True)
    return work / "dist" / "Projection"


def write_notices(folder: Path) -> None:
    """The engine is GPL-3.0, so say what is inside and where its source is."""
    folder.mkdir(parents=True)
    shutil.copy2(ROOT / "engine" / "UxPlay" / "LICENSE", folder / "UxPlay-GPL-3.0.txt")
    shutil.copy2(ROOT / "engine" / "gui-status.patch", folder)
    shutil.copytree(UCRT / "share" / "licenses", folder / "runtime")
    packages = (ROOT / "runtime" / "installed.txt").read_text().split()
    (folder / "THIRD-PARTY.txt").write_text("\n".join([
        f"Projection {VERSION} contains the following third-party software.",
        "",
        "UxPlay (GPL-3.0), https://github.com/FDH2/UxPlay",
        "  commit dcbeb072d537521037d9a3f99e9ce00cf0a93b71, with gui-status.patch",
        "  (in this folder) applied.",
        "",
        "Python (PSF license), Pillow (MIT-CMU), pystray (LGPL-3.0), pywebview",
        "(BSD-3-Clause), pythonnet and clr_loader (MIT), Microsoft WebView2 loader",
        "(BSD-style), PyInstaller bootloader (GPL-2.0 with exception).",
        "",
        "Libraries and plugins from MSYS2 UCRT64 packages. Licenses are in the",
        "runtime folder here; sources are at https://repo.msys2.org/mingw/sources/",
        "Versions used for this build (not every package contributes a file):",
        *(f"  {name}" for name in packages),
        "",
    ]), encoding="utf-8")


def find_inno() -> Path:
    for base, sub in [("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""),
                      ("ProgramFiles", "")]:
        path = Path(os.environ.get(base, "")) / sub / "Inno Setup 6" / "ISCC.exe"
        if path.exists():
            return path
    sys.exit("Inno Setup 6 not found: winget install JRSoftware.InnoSetup")


def main():
    compiler = find_inno()
    shutil.rmtree(STAGE, ignore_errors=True)
    shutil.copytree(freeze(), STAGE)
    shutil.copytree(ROOT / "web", STAGE / "web")
    for name in ["assets/icon.ico", "tools/allow_firewall.ps1"]:
        (STAGE / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, STAGE / name)
    files = runtime_files()
    for path in files:
        target = STAGE / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    write_notices(STAGE / "licenses")
    size = sum(f.stat().st_size for f in STAGE.rglob("*") if f.is_file())
    print(f"Staged {len(files)} runtime files; {size >> 20} MB in total", flush=True)
    if "--stage-only" in sys.argv:
        return
    subprocess.run([str(compiler), "/Qp", f"/DVersion={VERSION}",
                    str(ROOT / "tools" / "installer.iss")], check=True)
    setup = DIST / f"Projection-Setup-{VERSION}.exe"
    print(f"Built {setup} ({setup.stat().st_size >> 20} MB)")


if __name__ == "__main__":
    main()
