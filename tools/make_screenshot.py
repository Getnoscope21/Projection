"""Take the README screenshot of the control window, without showing it on screen.

The window is opened on a separate, invisible Windows desktop, with default
settings in a temporary folder, so nothing personal ends up in the picture and
the engine is not started. Run:
    .venv\\Scripts\\python tools\\make_screenshot.py
"""
import ctypes
import os
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "assets" / "screenshot.png"
TABS = [0, 1]               # General, Video and audio
GAP = 24

# Both must happen before the app is imported or any window exists.
os.environ["APPDATA"] = tempfile.mkdtemp()
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateDesktopW.restype = wintypes.HANDLE
user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
desktop = user32.CreateDesktopW("ProjectionShot", None, None, 0, 0x10000000, None)
if not desktop or not user32.SetThreadDesktop(desktop):
    sys.exit(f"Could not use a hidden desktop (error {ctypes.get_last_error()})")
ctypes.windll.shcore.SetProcessDpiAwareness(1)

from PIL import Image, ImageGrab  # noqa: E402
from tkinter import ttk  # noqa: E402

sys.path.insert(0, str(ROOT))
from app import config, system, ui  # noqa: E402

config.DEFAULTS.update(receive_on_launch=False,
                       record_dir=r"C:\Users\you\Videos\Mirror Receiver")
system.audio_outputs = lambda: {}
system.autostart_enabled = lambda: False


class _NoTray:
    icon = None


ui.App._build_tray = lambda self: setattr(self, "tray", _NoTray())
ui.App._check_firewall = lambda self: None


def find_notebook(widget):
    if isinstance(widget, ttk.Notebook):
        return widget
    for child in widget.winfo_children():
        found = find_notebook(child)
        if found:
            return found
    return None


def settle(root):
    for _ in range(10):
        root.update()
        root.after(30)


app = ui.App()
app._ready()                                   # the look while receiving
app.settings["receive_on_launch"] = True
app.vars["receive_on_launch"].set(True)
notebook = find_notebook(app.root)
shots = []
for index in TABS:
    notebook.select(index)
    app.root.focus_set()
    settle(app.root)
    hwnd = int(app.root.wm_frame(), 16)
    shots.append(ImageGrab.grab(window=hwnd).convert("RGB"))
app.root.destroy()

width = sum(s.width for s in shots) + GAP * (len(shots) - 1)
sheet = Image.new("RGBA", (width, max(s.height for s in shots)), (0, 0, 0, 0))
left = 0
for shot in shots:
    sheet.paste(shot, (left, 0))
    left += shot.width + GAP
sheet.save(OUTPUT)
print("Wrote", OUTPUT, sheet.size)
