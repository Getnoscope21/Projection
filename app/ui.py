"""The control window and tray icon. The mirrored screen opens in its own window.

The window is a web page (web/) shown with WebView2. The page asks for the state
a few times a second with Api.poll() and calls the other Api methods when you
click. Everything the app decides happens here, in Python.
"""
import ctypes
import os
import queue
import threading
import time
from collections import deque
from pathlib import Path

import pystray
import webview
from PIL import Image, ImageDraw

from . import APP_NAME, config, system, videowindow
from .frame import Frame
from .engine import Engine
from .watchdog import Watchdog, local_addresses

ICON_FILE = config.ROOT / "assets" / "icon.ico"      # made by tools/make_icon.py
PAGE = config.ROOT / "web" / "index.html"
# Put your own picture here to replace the clouds.
BACKGROUNDS = [config.DATA_DIR / f"background.{ext}" for ext in ("jpg", "png")]
WINDOW_SIZE = (420, 660)
SM_SHUTTINGDOWN = 0x2000


def tray_image(color: str) -> Image.Image:
    """The app icon with a status dot: green while receiving, gray when stopped."""
    with Image.open(ICON_FILE) as icon:
        icon.size = (64, 64)
        image = icon.convert("RGBA")
    ImageDraw.Draw(image).ellipse((38, 38, 63, 63), fill=color, outline="white", width=3)
    return image


class App:
    def __init__(self):
        self.settings = config.load()
        self.engine = Engine()
        self.lock = threading.RLock()  # the page, the tray and the loop all act
        self.tasks = queue.Queue()     # work handed to the loop
        self.window = None
        self._frame = None
        self.tray = None
        self.stopping = False
        self.wanted = False            # the user wants the receiver on
        self.client = ""
        self.pin = ""
        self._next_label = 0.0
        self.aspect = 0.0              # of the picture being mirrored
        self._pip = {}                 # window -> (aspect placed, rect before)
        self.phase = "stopped"         # stopped, waiting, ready, connected, pin, error
        self.status = "Stopped"
        self.detail = ""
        self.stats = ""
        self.video = ""
        self.recording_note = ""
        self.prompt = ""               # "record": the page should ask first
        self.version = 0               # goes up when the settings change
        self.log = deque(maxlen=300)   # (number, line)
        self.log_count = 0
        self.audio_devices = {}
        self.firewall_ok = True
        self.watchdog = Watchdog()
        self._next_watch = 0.0
        self._shape = None             # (aspect, tries left, next time)
        self._firewall_until = 0.0
        self._next_firewall = 0.0

    # ---- actions --------------------------------------------------------
    def start(self):
        if self.stopping:
            return
        self.wanted = True
        if self.engine.running:
            return
        addresses = local_addresses()
        if not addresses:
            # _watch() starts the engine once the network is up.
            self._set("waiting", "Waiting for the network",
                      "The receiver starts as soon as this PC is connected.")
            return
        problem = config.validate(self.settings)
        try:
            if problem:
                raise ValueError(problem)
            self.engine.start(self.settings)
        except (OSError, ValueError) as error:
            self.wanted = False
            self._set("error", "Could not start", str(error))
            return
        self.watchdog.started(addresses)
        self.aspect = 0.0
        self.video = ""
        self._shape = None
        self._pip = {}
        self.client = ""
        self.pin = ""
        self.recording_note = ""
        self._ready()

    def stop(self):
        self.wanted = False
        self.engine.stop()
        self.client = ""
        self.pin = ""
        self.stats = ""
        self.video = ""
        self.aspect = 0.0
        self._shape = None
        self._pip = {}
        self.recording_note = ""
        self._set("stopped", "Stopped", "")
        self._set_tray("gray")

    def toggle(self):
        self.stop() if self.wanted else self.start()

    def restart_if_running(self):
        if self.engine.running:
            self.stop()
            self.start()

    def toggle_record(self, confirmed=False) -> dict:
        """Recording is chosen when the engine starts, so this restarts it."""
        if self.engine.running and self.client and not confirmed:
            return {"confirm": "Changing recording disconnects the current device. "
                               "Start screen mirroring again afterwards."}
        self.settings["record"] = not self.settings["record"]
        config.save(self.settings)
        self.version += 1
        self.restart_if_running()
        return {}

    def toggle_pip(self):
        """Changes the mirror window only, so nothing restarts or disconnects."""
        self.settings["pip"] = not self.settings["pip"]
        config.save(self.settings)
        self._next_label = 0.0         # act at the next tick

    def apply(self, changes: dict, confirmed=False) -> dict:
        """Save the settings the page changed. Returns {"error"}, {"confirm"} or {}."""
        new = dict(self.settings)
        for key, default in config.DEFAULTS.items():
            if key in changes and key != "record":
                try:
                    new[key] = type(default)(changes[key])
                except (TypeError, ValueError):
                    return {"error": f"Bad value for {key}."}
        problem = config.validate(new)
        if problem:
            return {"error": problem}
        restart = (self.engine.running
                   and config.restart_key(new) != config.restart_key(self.settings))
        if restart and self.client and not confirmed:
            return {"confirm": "Applying this disconnects the current device."}
        previous_fit = self.settings["picture_fit"]
        self.settings = new
        config.save(new)
        if "autostart" in changes:
            system.set_autostart(bool(changes["autostart"]))
        if "start_menu" in changes:
            try:
                system.set_start_menu(bool(changes["start_menu"]))
            except Exception as error:
                return {"error": f"Could not update Start menu shortcut: {error}"}
        self.version += 1
        if restart:
            self.restart_if_running()
        elif self.engine.running and new["picture_fit"] != previous_fit:
            if new["picture_fit"] == config.FIT_WINDOW and not new["pip"] and self.aspect > 0:
                self._shape = (self.aspect, 20, 0.0)
            else:
                self._shape = None
            if new["pip"]:
                self._next_label = 0.0
        return {}

    def open_recordings(self):
        folder = Path(self.settings["record_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def allow_firewall(self):
        system.request_firewall_rule()
        # The Windows prompt may take a while to answer, so keep checking.
        self._firewall_until = time.monotonic() + 90

    def check_firewall(self):
        def check():
            allowed = system.firewall_allowed()
            self.tasks.put(lambda: setattr(self, "firewall_ok", allowed))
        threading.Thread(target=check, daemon=True).start()

    def find_audio_devices(self):
        def find():
            devices = system.audio_outputs()
            self.tasks.put(lambda: setattr(self, "audio_devices", devices))
        threading.Thread(target=find, daemon=True).start()

    def quit(self):
        with self.lock:
            self.stopping = True
            self.wanted = False
            self.engine.stop()
        if self.tray:
            self.tray.stop()
        if self.window:
            self.window.destroy()

    # ---- state ----------------------------------------------------------
    def _set(self, phase, status, detail):
        self.phase, self.status, self.detail = phase, status, detail

    def _ready(self):
        self.pin = ""
        self.stats = ""
        self._set("ready", "Ready to mirror",
                  "On your device, open Control Center, tap Screen Mirroring and "
                  f"choose “{self.settings['name']}”.")
        self._set_tray("#2e9e5b")

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            return {
                "phase": self.phase, "status": self.status, "detail": self.detail,
                "pin": self.pin, "stats": self.stats, "note": self.recording_note,
                "running": self.wanted, "record": self.settings["record"],
                "pip": self.settings["pip"],
                "maximized": bool(self._frame and self._frame.maximized),
                "firewall": self.firewall_ok, "prompt": self.prompt,
                "version": self.version, "audio": list(self.audio_devices.items()),
                "log": [line for number, line in self.log if number > since],
                "logCount": self.log_count,
            }

    def _append_log(self, line):
        self.log_count += 1
        self.log.append((self.log_count, line))

    def _handle(self, process, kind, values):
        if process is not self.engine.process:
            return
        if kind == "log":
            if values:
                self._append_log(values[0])
                self._note_recording(values[0])
        elif kind == "connected":
            model, name = (values + ["", ""])[:2]
            self.client = videowindow.device_label(name, model)
            self.pin = ""
            self._set("connected", f"Connected to {self.client}", model)
        elif kind == "disconnected" and (self.client or self.pin):
            self.client = ""
            self._ready()
        elif kind == "pin" and values:
            self.pin = values[0]
            self._set("pin", "Enter this PIN", "Type it on your device.")
            self.show()
        elif kind == "video" and len(values) >= 3:
            try:
                width, height = int(values[0]), int(values[1])
            except ValueError:
                return
            self.video = f"{width} × {height}  {values[2]}"
            self.aspect = width / max(height, 1)
            if self.settings["picture_fit"] == config.FIT_WINDOW and not self.settings["pip"]:
                self._shape = (self.aspect, 20, 0.0)
        elif kind == "stats" and len(values) >= 2:
            try:
                fps, kbps = float(values[0]), float(values[1])
            except ValueError:
                return
            self.stats = f"{self.video}  ·  {fps:.0f} fps  ·  {kbps / 1000:.1f} Mbit/s"
        elif kind == "exited":
            self.engine.process = None
            code = values[0] if values else -1
            if self.watchdog.may_restart_after_crash(time.monotonic()):
                self._append_log(f"Engine exited with code {code}; restarting.")
                self.client = ""
                self.start()
                return
            self.stop()
            self._set("error", "The engine stopped unexpectedly",
                      f"Exit code {code}. See the log under Options.")

    def _note_recording(self, line):
        """Show whether a recording really started, from the engine's messages."""
        if "Started recording to:" in line:
            name = line.split("Started recording to:", 1)[1].strip()
            self.recording_note = f"Recording to {name}"
        elif "Stopped recording" in line:
            self.recording_note = ""
        elif "Mux pipeline error" in line:
            self.recording_note = "Recording failed. See the log under Options."

    def _run_window_work(self, shape_job, mirror_job):
        """Operate on the engine's foreign window without holding self.lock."""
        if shape_job is not None:
            pid, aspect, tries = shape_job
            found = videowindow.windows_of(pid) if aspect > 0 else []
            for window in found:
                videowindow.shape(window, aspect)
            with self.lock:
                if self.engine.pid == pid and self._shape is None and not found and tries > 0:
                    self._shape = (aspect, tries - 1, time.monotonic() + 0.25)

        if mirror_job is not None:
            pid, title, pip_enabled, aspect, picture_fit, pip_state = mirror_job
            windows = videowindow.windows_of(pid)
            reschedule_shape = False
            for window in windows:
                # Otherwise it is called "Direct3D11 renderer".
                videowindow.label(window, title, str(ICON_FILE))
                if not pip_enabled:
                    if window in pip_state:
                        saved = pip_state.pop(window)[1]
                        videowindow.leave_picture_in_picture(window, saved)
                        rect = saved[0] if isinstance(saved, tuple) and len(saved) == 2 and isinstance(saved[0], tuple) else saved
                        if (not rect or rect[2] <= 0 or rect[3] <= 0) and picture_fit == config.FIT_WINDOW and aspect > 0:
                            reschedule_shape = True
                else:
                    pip_aspect = aspect
                    if picture_fit == config.FIT_FILL:    # cropped to the screen
                        width, height = config.screen_aspect().split("/")
                        pip_aspect = int(width) / max(int(height), 1)
                    placed = pip_state.get(window)
                    # Place it once, and again if the device is turned; otherwise leave it
                    # wherever you have dragged or resized it to.
                    if placed is None or placed[0] != pip_aspect:
                        before = placed[1] if placed else videowindow.window_state(window)
                        if videowindow.picture_in_picture(window, pip_aspect):
                            pip_state[window] = (pip_aspect, before)
                    elif not videowindow.is_topmost(window):
                        videowindow.keep_on_top(window)
            updated_pip = {w: v for w, v in pip_state.items() if w in windows}
            with self.lock:
                if self.engine.pid == pid:
                    self._pip = updated_pip
                    if reschedule_shape and self._shape is None:
                        self._shape = (aspect, 20, time.monotonic() + 0.3)

    def _watch(self):
        """Start, or restart, the engine when needed."""
        if not self.wanted:
            return
        if not self.engine.running:
            # Waiting for the network. A dead engine is handled by "exited".
            if self.engine.process is None and local_addresses():
                self.start()
        elif self.watchdog.check(time.time(), local_addresses(),
                                 bool(self.client or self.pin)) == "restart":
            self._append_log("Network changed or PC woke up; restarting.")
            self.engine.stop()
            self.start()

    def tick(self):
        """One turn of the background loop. Returns foreign-window work to run unlocked."""
        now = time.monotonic()
        if system.show_requested():
            self.show()
        while not self.tasks.empty():
            self.tasks.get()()
        # Bounded so a chatty engine cannot hold the lock for long.
        for _ in range(200):
            if self.engine.events.empty():
                break
            self._handle(*self.engine.events.get())
        pid = self.engine.pid
        shape_job = None
        if self._shape and now >= self._shape[2]:
            aspect, tries, _ = self._shape
            self._shape = None
            if pid is not None and aspect > 0:
                shape_job = (pid, aspect, tries)
        mirror_job = None
        if now >= self._next_label and pid is not None:
            self._next_label = now + 0.5       # the window can be recreated
            mirror_job = (
                pid,
                f"{self.client or 'Device'} - Connected",
                self.settings["pip"],
                self.aspect,
                self.settings["picture_fit"],
                dict(self._pip),
            )
        if now >= self._next_watch:
            self._next_watch = now + 5
            self._watch()
        if now < self._firewall_until and now >= self._next_firewall:
            self._next_firewall = now + 3
            self.check_firewall()
        return shape_job, mirror_job

    def _loop(self):
        # Not under the lock: this waits for the window to appear.
        if self.window and self.window.events.shown.wait(20):
            frame = self.frame()
            if frame:
                frame.allow_minimize()
        with self.lock:
            self.check_firewall()
            self.find_audio_devices()
            if self.settings["receive_on_launch"]:
                self.start()
        while not self.stopping:
            shape_job = mirror_job = None
            try:
                with self.lock:
                    if not self.stopping:
                        shape_job, mirror_job = self.tick()
                if not self.stopping and (shape_job is not None or mirror_job is not None):
                    self._run_window_work(shape_job, mirror_job)
            except Exception as error:
                with self.lock:
                    self._append_log(f"Internal error: {error}")
            time.sleep(0.1)

    # ---- window and tray ------------------------------------------------
    def frame(self):
        """Handles for the window itself, which draws its own title bar."""
        with self.lock:
            if self._frame is None and self.window and getattr(self.window, "native", None):
                self._frame = Frame(self.window.native.Handle.ToInt64())
            return self._frame

    def show(self):
        if self.window and not self.stopping:
            self.window.show()
            frame = self.frame()
            if frame:
                frame.allow_minimize()
                videowindow.bring_to_front(frame.hwnd)

    def close_window(self):
        """The title bar's X: to the tray."""
        self.window.hide()

    def _on_closing(self):
        """Closing the window keeps the app in the tray."""
        if self.stopping or ctypes.windll.user32.GetSystemMetrics(SM_SHUTTINGDOWN):
            return True
        self.window.hide()
        return False

    def _tray_record(self):
        result = self.toggle_record()
        if "confirm" in result:
            self.prompt = "record"
            self.show()

    def _build_tray(self):
        def on_loop(action):
            return lambda *_: self.tasks.put(action)

        menu = pystray.Menu(
            pystray.MenuItem("Open", on_loop(self.show), default=True),
            pystray.MenuItem("Start / stop receiving", on_loop(self.toggle)),
            pystray.MenuItem("Picture in picture", on_loop(self.toggle_pip),
                             checked=lambda _: self.settings["pip"]),
            pystray.MenuItem("Recording", on_loop(self._tray_record),
                             checked=lambda _: self.settings["record"]),
            # Not on the loop: closing the window must not hold the lock.
            pystray.MenuItem("Quit", lambda *_: self.quit()))
        self.tray = pystray.Icon(APP_NAME, tray_image("gray"), APP_NAME, menu)
        self.tray.run_detached()

    def _set_tray(self, color):
        if self.tray:
            self.tray.icon = tray_image(color)

    def create_window(self, **options):
        width, height = WINDOW_SIZE
        self.window = webview.create_window(
            APP_NAME, url=PAGE.as_uri(), js_api=Api(self), width=width,
            height=height, min_size=(380, 540), background_color="#eef0f4",
            hidden=options.pop("hidden", self.settings["start_minimized"]),
            frameless=True, easy_drag=False, **options)
        self.window.events.closing += self._on_closing
        return self.window

    def run(self):
        # Its own taskbar group and icon, even when started with pythonw.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Projection")
        self.create_window()
        self._build_tray()
        try:
            webview.start(self._loop, gui="edgechromium", icon=str(ICON_FILE))
        finally:
            self.stopping = True
            self.engine.stop()
            self.tray.stop()


class Api:
    """What the page may call. pywebview runs each call on its own thread.

    Attributes start with "_" so pywebview does not expose them to the page.
    """

    def __init__(self, app: App):
        self._app = app

    def init(self) -> dict:
        app = self._app
        background = next((p for p in BACKGROUNDS if p.exists()), None)
        with app.lock:
            settings = dict(app.settings)
        return {
            "name": APP_NAME,
            "settings": settings,
            "autostart": system.autostart_enabled(),
            "start_menu": system.start_menu_enabled(),
            "background": background.as_uri() if background else "",
            "choices": {
                "resolution": list(config.RESOLUTIONS),
                "picture_fit": config.PICTURE_FITS,
                "video_output": config.VIDEO_OUTPUTS,
                "pin_mode": config.PIN_MODES,
            },
        }

    def poll(self, since=0) -> dict:
        return self._app.snapshot(since)

    def toggle(self):
        with self._app.lock:
            self._app.toggle()

    def toggle_record(self, confirmed=False) -> dict:
        with self._app.lock:
            self._app.prompt = ""
            return self._app.toggle_record(confirmed)

    def window_minimize(self):
        frame = self._app.frame()
        if frame:
            frame.minimize()

    def window_maximize(self):
        frame = self._app.frame()
        if frame:
            frame.toggle_maximize()

    def window_close(self):
        self._app.close_window()

    def window_drag(self, mode):
        frame = self._app.frame()
        if frame:
            frame.drag(mode)               # returns when the button is released

    def toggle_pip(self):
        with self._app.lock:
            self._app.toggle_pip()

    def dismiss_prompt(self):
        self._app.prompt = ""

    def apply(self, changes, confirmed=False) -> dict:
        with self._app.lock:
            return self._app.apply(changes, confirmed)

    def open_recordings(self):
        self._app.open_recordings()

    def allow_firewall(self):
        self._app.allow_firewall()

    def browse(self, current="") -> str:
        chosen = self._app.window.create_file_dialog(
            webview.FileDialog.FOLDER, directory=current)
        return str(Path(chosen[0])) if chosen else ""


def main():
    if system.already_running():
        system.request_show()
        return
    system.refresh_autostart()
    try:
        App().run()
    except webview.errors.WebViewException as error:
        ctypes.windll.user32.MessageBoxW(
            None, f"The window could not be opened.\n\n{error}\n\nInstall the "
                  "Microsoft Edge WebView2 Runtime and try again.", APP_NAME, 0x10)
