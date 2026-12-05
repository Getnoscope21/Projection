"""Download MSYS2 UCRT64 packages into ./runtime without running pacman.

pacman needs the MSYS2 shell, which cannot fork on PCs with Mandatory ASLR.
The compiler and GStreamer are ordinary Windows programs, so unpacking the
official packages is enough. Each download is checked against the SHA-256 in
the MSYS2 repository database.

Usage:  .venv\\Scripts\\python tools\\fetch_runtime.py
"""
import hashlib
import io
import re
import ssl
import sys
import tarfile
import urllib.request
from pathlib import Path

import certifi
import zstandard

REPO = "https://repo.msys2.org/mingw/ucrt64/"
ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "runtime"
CACHE = DEST / "cache"
PREFIX = "mingw-w64-ucrt-x86_64-"

WANTED = [
    # build tools
    "gcc", "cmake", "ninja", "pkgconf",
    # UxPlay libraries
    "libplist", "openssl", "gstreamer", "gst-plugins-base",
    # GStreamer plugins used at run time
    "gst-plugins-good", "gst-plugins-bad", "gst-libav",
]


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "runtime-fetcher"})
    with urllib.request.urlopen(request, timeout=300,
                                context=ssl.create_default_context(cafile=certifi.where())) as response:
        return response.read()


def unzstd(data: bytes) -> bytes:
    return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read()


def load_database():
    raw = download(REPO + "ucrt64.db")
    if raw[:4] == b"\x28\xb5\x2f\xfd":
        raw = unzstd(raw)
    packages, provides = {}, {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
        for member in archive.getmembers():
            if not member.name.endswith("/desc"):
                continue
            text = archive.extractfile(member).read().decode("utf-8")
            fields = {}
            for block in text.strip().split("\n\n"):
                lines = block.split("\n")
                fields[lines[0].strip("%")] = lines[1:]
            name = fields["NAME"][0]
            packages[name] = fields
            for item in fields.get("PROVIDES", []):
                provides.setdefault(re.split("[<>=]", item)[0], name)
    return packages, provides


def resolve(packages, provides):
    todo = [PREFIX + name for name in WANTED]
    chosen = {}
    while todo:
        name = re.split("[<>=]", todo.pop())[0]
        if name not in packages:
            if name not in provides:
                sys.exit(f"Package not found: {name}")
            name = provides[name]
        if name in chosen:
            continue
        chosen[name] = packages[name]
        todo.extend(packages[name].get("DEPENDS", []))
    return chosen


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    chosen = resolve(*load_database())
    total = sum(int(p["CSIZE"][0]) for p in chosen.values())
    unpacked = sum(int(p["ISIZE"][0]) for p in chosen.values())
    print(f"{len(chosen)} packages, {total >> 20} MB download, "
          f"{unpacked >> 20} MB unpacked", flush=True)
    if "--list" in sys.argv:
        return

    done_file = DEST / "installed.txt"
    done = set(done_file.read_text().splitlines()) if done_file.exists() else set()
    for index, (name, info) in enumerate(sorted(chosen.items()), 1):
        filename = info["FILENAME"][0]
        if filename in done:
            continue
        print(f"[{index}/{len(chosen)}] {name}", flush=True)
        data = download(REPO + filename.replace("~", "%7E"))
        if hashlib.sha256(data).hexdigest() != info["SHA256SUM"][0]:
            sys.exit(f"Checksum mismatch for {filename}")
        if filename.endswith(".zst"):
            data = unzstd(data)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
            members = [m for m in archive.getmembers()
                       if m.name.startswith("ucrt64/")]
            archive.extractall(DEST, members=members, filter="tar")
        with done_file.open("a") as handle:
            handle.write(filename + "\n")
    print("Runtime ready:", DEST / "ucrt64")


if __name__ == "__main__":
    main()
