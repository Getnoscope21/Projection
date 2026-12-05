"""Compile engine/UxPlay and install uxplay.exe next to its DLLs in runtime/.

Run tools/fetch_runtime.py once first. Re-run this after editing engine sources.
Usage:  .venv\\Scripts\\python tools\\build_engine.py
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UCRT = ROOT / "runtime" / "ucrt64"
BUILD = ROOT / "engine" / "build"


def main():
    if not (UCRT / "bin" / "gcc.exe").exists():
        sys.exit("Runtime missing: run tools/fetch_runtime.py first.")
    windows = os.environ.get("SystemRoot", r"C:\Windows")
    env = dict(os.environ)
    # Keep other toolchains (Git, MSYS2) off PATH so their DLLs are never loaded.
    env["PATH"] = os.pathsep.join([str(UCRT / "bin"), windows + r"\System32", windows])
    env["PKG_CONFIG_PATH"] = str(UCRT / "lib" / "pkgconfig")

    def run(*command):
        subprocess.run([str(c) for c in command], env=env, check=True)

    cmake = UCRT / "bin" / "cmake.exe"
    # --fresh discards cached paths, so rebuilding works after moving the folder.
    run(cmake, "--fresh", "-G", "Ninja", "-S", ROOT / "engine" / "UxPlay", "-B", BUILD,
        "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_PREFIX_PATH={UCRT.as_posix()}")
    run(cmake, "--build", BUILD)
    shutil.copy2(BUILD / "uxplay.exe", UCRT / "bin" / "uxplay.exe")
    print("Built:", UCRT / "bin" / "uxplay.exe")


if __name__ == "__main__":
    main()
