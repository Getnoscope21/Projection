"""Take the README screenshot of the control window, without showing anything.

Headless Edge draws the real page (web/) with a stand-in for the app that
reports demo values, so nothing personal ends up in the picture. Run:
    .venv\\Scripts\\python tools\\make_screenshot.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402

OUTPUT = ROOT / "assets" / "screenshot.png"
SIZE = (420, 760)
SCALE = 1.5
# Headless Edge will not lay a page out narrower than this, so the page is
# drawn in a frame of the right size and the picture is cropped to it.
CANVAS = (600, 760)
GAP = 36


def edge() -> str:
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        path = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if path.exists():
            return str(path)
    sys.exit("Microsoft Edge was not found.")


def stand_in(options_open: bool) -> str:
    settings = dict(config.DEFAULTS, record_dir=r"C:\Users\you\Videos\Mirror Receiver")
    init = {"name": config.APP_NAME, "settings": settings, "autostart": False,
            "background": "", "choices": {
                "resolution": list(config.RESOLUTIONS), "picture_fit": config.PICTURE_FITS,
                "video_output": config.VIDEO_OUTPUTS, "pin_mode": config.PIN_MODES}}
    state = {"phase": "ready", "status": "Ready to mirror", "pin": "", "stats": "",
             "note": "", "running": True, "record": False, "pip": False, "maximized": False, "firewall": True,
             "prompt": "", "version": 0, "audio": [], "log": [], "logCount": 0,
             "detail": "On your device, open Control Center, tap Screen Mirroring "
                       f"and choose \u201c{config.APP_NAME}\u201d."}
    open_options = ("setTimeout(() => document.querySelector('.disclosure.main').click(), 50);"
                    if options_open else "")
    return f"""<script>
window.pywebview = {{ api: {{
  init: async () => ({json.dumps(init)}),
  poll: async () => ({json.dumps(state)}),
}} }};
addEventListener("load", () => {{ dispatchEvent(new Event("pywebviewready")); {open_options} }});
</script>
<style>*, *::before, *::after {{ transition: none !important; animation: none !important; }}</style>
"""


def shoot(folder: Path, name: str, options_open: bool) -> Image.Image:
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    page = page.replace("</body>", stand_in(options_open) + "</body>")
    page = page.replace("../assets/icon.ico", (ROOT / "assets" / "icon.ico").as_uri())
    (folder / f"{name}.html").write_text(page, encoding="utf-8")
    width, height = SIZE
    (folder / f"{name}-frame.html").write_text(
        f'<!doctype html><body style="margin:0"><iframe src="{name}.html" '
        f'style="border:0;display:block;width:{width}px;height:{height}px"></iframe>',
        encoding="utf-8")
    picture = folder / f"{name}.png"
    subprocess.run(
        [edge(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
         "--no-first-run", f"--user-data-dir={folder / 'profile'}",
         f"--force-device-scale-factor={SCALE}", "--virtual-time-budget=3000",
         f"--window-size={CANVAS[0]},{CANVAS[1]}", f"--screenshot={picture}",
         (folder / f"{name}-frame.html").as_uri()],
        check=True, capture_output=True, timeout=90)
    with Image.open(picture) as image:
        return image.convert("RGBA").crop((0, 0, round(width * SCALE), round(height * SCALE)))


def rounded(image: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1),
                                           radius, fill=255)
    image.putalpha(mask)
    return image


def main():
    folder = Path(tempfile.mkdtemp())
    try:
        for name in ("style.css", "app.js", "clouds.jpg", "clouds-wide.jpg"):
            shutil.copy2(ROOT / "web" / name, folder)
        shots = [rounded(shoot(folder, "closed", False), 24),
                 rounded(shoot(folder, "open", True), 24)]
        sheet = Image.new("RGBA", (sum(s.width for s in shots) + GAP, shots[0].height),
                          (0, 0, 0, 0))
        left = 0
        for shot in shots:
            sheet.paste(shot, (left, 0))
            left += shot.width + GAP
        sheet.save(OUTPUT, optimize=True)
        print("Wrote", OUTPUT, sheet.size)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
