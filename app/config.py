"""Settings, and how they turn into engine (uxplay) command-line options.

To add a feature: add a default here, translate it in engine_args(), then add a
widget for it in ui.py. `uxplay -h` lists every engine option.
"""
import ctypes
import json
import os
import shlex
import sys
import time
from pathlib import Path

from . import APP_NAME

# Installed as an .exe, everything sits beside it; otherwise in the project folder.
FROZEN = getattr(sys, "frozen", False)
ROOT = (Path(sys.executable).parent if FROZEN
        else Path(__file__).resolve().parent.parent)
ENGINE_BIN = ROOT / "runtime" / "ucrt64" / "bin"
ENGINE_EXE = ENGINE_BIN / "uxplay.exe"
DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
SETTINGS_FILE = DATA_DIR / "settings.json"
LOG_FILE = DATA_DIR / "engine.log"

PORT = 35000  # the engine uses TCP and UDP 35000-35002

RESOLUTIONS = {"1080p": "1920x1080", "2K (1440p)": "2560x1440", "4K": "3840x2160"}
VIDEO_OUTPUTS = ["d3d11videosink", "d3d12videosink", "autovideosink"]
FIT_WINDOW = "Window matches the picture"
FIT_FILL = "Fill the screen (landscape; crops edges)"
FIT_STRETCH = "Stretch to fill"
FIT_ORIGINAL = "Leave the window as it is"
PICTURE_FITS = [FIT_WINDOW, FIT_FILL, FIT_STRETCH, FIT_ORIGINAL]
PIN_MODES = ["Off", "New PIN for each new device", "Fixed PIN"]

DEFAULTS = {
    "name": APP_NAME,
    "resolution": "1080p",
    "fps": 60,
    "fullscreen": False,
    "video_output": "d3d11videosink",
    "picture_fit": FIT_WINDOW,
    "pip": False,                # small mirror window that stays on top
    "low_delay": True,           # show frames on arrival, not by time stamp
    "audio_device": "",          # "" = Windows default output
    "audio_off": False,
    "pin_mode": "Off",
    "pin": "",
    "takeover": True,            # a new device may replace the connected one
    "youtube": False,
    "record": False,
    "record_dir": str(Path.home() / "Videos" / APP_NAME),
    "receive_on_launch": True,
    "start_minimized": False,
    "extra_args": "",
}


def load() -> dict:
    settings = dict(DEFAULTS)
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            settings.update({k: v for k, v in saved.items()
                             if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
    except (OSError, ValueError):
        pass
    if settings["resolution"] not in RESOLUTIONS:
        settings["resolution"] = DEFAULTS["resolution"]
    if settings["video_output"] not in VIDEO_OUTPUTS:
        settings["video_output"] = DEFAULTS["video_output"]
    if settings["picture_fit"] not in PICTURE_FITS:
        settings["picture_fit"] = DEFAULTS["picture_fit"]
    if settings["pin_mode"] not in PIN_MODES:
        settings["pin_mode"] = DEFAULTS["pin_mode"]
    if settings["fps"] not in (30, 60):
        settings["fps"] = DEFAULTS["fps"]
    return settings


def save(settings: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def validate(settings: dict) -> str:
    """Return a message describing the first bad setting, or ""."""
    if not settings["name"].strip():
        return "Give the receiver a name."
    if settings["resolution"] not in RESOLUTIONS:
        return "Choose a supported quality."
    if settings["fps"] not in (30, 60):
        return "Frame rate must be 30 or 60 fps."
    if settings["video_output"] not in VIDEO_OUTPUTS:
        return "Choose a supported video renderer."
    if settings["picture_fit"] not in PICTURE_FITS:
        return "Choose a supported picture mode."
    if settings["pin_mode"] not in PIN_MODES:
        return "Choose a supported PIN mode."
    if settings["pin_mode"] == "Fixed PIN":
        pin = settings["pin"]
        if not (len(pin) == 4 and pin.isdigit() and pin != "0000"):
            return "The fixed PIN must be four digits (0001-9999)."
    try:
        shlex.split(settings["extra_args"])
    except ValueError as error:
        return f"Extra engine options: {error}"
    return ""


def restart_key(settings: dict) -> tuple:
    """Changes whenever the running engine would need restarting."""
    args = engine_args(settings)
    if settings["record"]:
        del args[args.index("-mp4") + 1]        # the time-stamped file name
    return args, settings["record"] and settings["record_dir"]


def screen_aspect() -> str:
    metrics = ctypes.windll.user32.GetSystemMetrics
    return f"{metrics(0)}/{metrics(1)}"


def video_args(settings: dict) -> list:
    """The video output, and how the picture is fitted into its window."""
    sink = settings["video_output"]
    fit = settings["picture_fit"]
    args = []
    if fit == FIT_STRETCH:
        # Giving the sink any option stops the engine adding its own full-screen
        # ones, so they are repeated here.
        if sink == "d3d12videosink":
            full = "fullscreen=true" if settings["fullscreen"] else "fullscreen-on-alt-enter=true"
        else:
            sink = "d3d11videosink"
            full = ("fullscreen-toggle-mode=property fullscreen=true"
                    if settings["fullscreen"] else "fullscreen-toggle-mode=alt-enter")
        sink = f"{sink} force-aspect-ratio=false {full}"
    elif fit == FIT_FILL:
        # Cropping needs frames in normal memory, hence the leading video/x-raw.
        args += ["-vc", f"video/x-raw ! aspectratiocrop aspect-ratio={screen_aspect()} ! videoconvert"]
    return args + ["-vs", sink]


def engine_args(settings: dict) -> list:
    size = RESOLUTIONS.get(settings["resolution"], "1920x1080")
    args = [
        "-n", settings["name"].strip(), "-nh",
        "-p", str(PORT),
        "-s", f"{size}@60",
        "-fps", str(settings["fps"]),
        "-nofreeze",
        *video_args(settings),
    ]
    if settings["low_delay"]:
        args += ["-vsync", "no"]
    if settings["resolution"] != "1080p":
        args.append("-h265")     # Apple devices need H.265 above 1080p
    if settings["fullscreen"]:
        args.append("-fs")
    if settings["audio_off"]:
        args += ["-as", "0"]
    elif settings["audio_device"]:
        args += ["-as", f'wasapi2sink device="{settings["audio_device"]}"']
    if settings["pin_mode"] != "Off":
        if settings["pin_mode"] == "Fixed PIN":
            args += ["-pin", settings["pin"]]
        else:
            args.append("-pin")
        args += ["-reg", str(DATA_DIR / "trusted-devices.txt"),
                 "-key", str(DATA_DIR / "receiver-key.pem")]
    if settings["takeover"]:
        args.append("-nohold")
    if settings["youtube"]:
        args.append("-hls")
    if settings["record"]:
        # A bare file name: the engine runs inside the recording folder, which
        # avoids GStreamer's trouble with spaces and backslashes in paths.
        args += ["-mp4", time.strftime("mirror_%Y%m%d_%H%M%S")]
    args += shlex.split(settings["extra_args"])
    return args
