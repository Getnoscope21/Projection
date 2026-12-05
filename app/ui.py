"""The control window and tray icon. The mirrored screen opens in its own window."""
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pystray
from PIL import Image, ImageDraw

from . import APP_NAME, config, system, videowindow
from .engine import Engine
from .watchdog import Watchdog, local_addresses

DEFAULT_AUDIO = "Windows default"


ICON_FILE = config.ROOT / "assets" / "icon.ico"      # made by tools/make_icon.py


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
        self.tasks = queue.Queue()   # work handed to the UI thread
        self.audio_devices = {}
        self.client = ""
        self.stopping = False
        self.wanted = False          # the user wants the receiver on
        self.pin_shown = False
        self.recording_note = ""
        self.watchdog = Watchdog()

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.iconbitmap(default=str(ICON_FILE))
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)  # to tray
        self.vars = {}
        self._build()
        self._load_into_widgets()
        self._build_tray()

        threading.Thread(target=self._find_audio_devices, daemon=True).start()
        self.root.after(100, self._poll)
        self.root.after(5000, self._watch)
        self.root.after(200, self._check_firewall)
        if self.settings["receive_on_launch"]:
            self.root.after(300, self.start)
        if self.settings["start_minimized"]:
            self.root.withdraw()

    # ---- layout ---------------------------------------------------------
    def _build(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.grid(sticky="nsew")

        self.status = tk.StringVar(value="Stopped")
        self.detail = tk.StringVar()
        self.stats = tk.StringVar()
        self.recording = tk.StringVar()
        ttk.Label(outer, textvariable=self.status,
                  font=("Segoe UI", 15, "bold")).grid(sticky="w")
        ttk.Label(outer, textvariable=self.detail, wraplength=440).grid(sticky="w")
        ttk.Label(outer, textvariable=self.stats).grid(sticky="w")
        ttk.Label(outer, textvariable=self.recording, foreground="#c0392b",
                  wraplength=440).grid(sticky="w")

        buttons = ttk.Frame(outer)
        buttons.grid(sticky="w", pady=(8, 8))
        self.start_button = ttk.Button(buttons, text="Start", command=self.toggle)
        self.start_button.grid(row=0, column=0, padx=(0, 6))
        self.record_button = ttk.Button(buttons, command=self.toggle_record)
        self.record_button.grid(row=0, column=1, padx=(0, 6))
        ttk.Button(buttons, text="Open recordings",
                   command=self.open_recordings).grid(row=0, column=2)

        self.firewall_bar = ttk.Frame(outer)
        ttk.Label(self.firewall_bar, wraplength=300,
                  text="Windows Firewall may stop your devices finding this PC.").grid(
                      row=0, column=0, padx=(0, 8))
        ttk.Button(self.firewall_bar, text="Allow in firewall",
                   command=self.allow_firewall).grid(row=0, column=1)
        # Give the hidden bar its own row, or the tabs would take its place.
        bar_row = outer.grid_size()[1]
        self.firewall_bar.grid(row=bar_row, sticky="w", pady=(0, 8))
        self.firewall_bar.grid_remove()

        tabs = ttk.Notebook(outer)
        tabs.grid(row=bar_row + 1, sticky="ew")
        general = ttk.Frame(tabs, padding=10)
        video = ttk.Frame(tabs, padding=10)
        advanced = ttk.Frame(tabs, padding=10)
        log = ttk.Frame(tabs, padding=4)
        tabs.add(general, text="General")
        tabs.add(video, text="Video and audio")
        tabs.add(advanced, text="Advanced")
        tabs.add(log, text="Log")

        self._entry(general, "Receiver name", "name")
        self._combo(general, "Require PIN", "pin_mode", config.PIN_MODES)
        self._entry(general, "Fixed PIN", "pin")
        self._check(general, "Start receiving when the app opens", "receive_on_launch")
        self._check(general, "Start hidden in the tray", "start_minimized")
        self.autostart = tk.BooleanVar(value=system.autostart_enabled())
        ttk.Checkbutton(general, text="Start with Windows",
                        variable=self.autostart).grid(column=1, sticky="w")

        self._combo(video, "Resolution", "resolution", list(config.RESOLUTIONS))
        self._combo(video, "Frame rate", "fps", [30, 60])
        self._combo(video, "Picture", "picture_fit", config.PICTURE_FITS)
        self._check(video, "Low delay", "low_delay")
        self._check(video, "Open the mirror window full screen", "fullscreen")
        self.audio_box = self._combo(video, "Sound output", "audio_device", [DEFAULT_AUDIO])
        self._check(video, "No sound", "audio_off")

        self._combo(advanced, "Video renderer", "video_output", config.VIDEO_OUTPUTS)
        self._check(advanced, "A new device can take over", "takeover")
        self._check(advanced, "YouTube app casting (experimental)", "youtube")
        self._entry(advanced, "Recording folder", "record_dir")
        ttk.Button(advanced, text="Browse...", command=self.browse).grid(column=1, sticky="w")
        self._entry(advanced, "Extra engine options", "extra_args")

        self.log = tk.Text(log, width=62, height=11, state="disabled",
                           font=("Consolas", 8), wrap="word")
        self.log.grid()

        ttk.Button(outer, text="Save and apply", command=self.apply).grid(
            sticky="e", pady=(8, 0))

    def _row(self, parent, label):
        row = parent.grid_size()[1]
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w",
                                           padx=(0, 10), pady=3)
        return row

    def _entry(self, parent, label, key):
        row = self._row(parent, label)
        self.vars[key] = tk.StringVar()
        ttk.Entry(parent, textvariable=self.vars[key], width=38).grid(
            row=row, column=1, sticky="w")

    def _combo(self, parent, label, key, values):
        row = self._row(parent, label)
        self.vars[key] = tk.StringVar()
        box = ttk.Combobox(parent, textvariable=self.vars[key], values=values,
                           state="readonly", width=35)
        box.grid(row=row, column=1, sticky="w")
        return box

    def _check(self, parent, label, key):
        self.vars[key] = tk.BooleanVar()
        ttk.Checkbutton(parent, text=label, variable=self.vars[key]).grid(
            column=1, sticky="w", pady=2)

    # ---- settings -------------------------------------------------------
    def _load_into_widgets(self):
        for key, var in self.vars.items():
            var.set(self.settings[key])
        self._show_audio_choice()
        self._update_record_button()

    def _show_audio_choice(self):
        saved = self.settings["audio_device"]
        name = next((n for n, d in self.audio_devices.items() if d == saved), None)
        if not saved:
            name = DEFAULT_AUDIO
        self.vars["audio_device"].set(name or saved)

    def _read_widgets(self) -> dict:
        new = dict(self.settings)
        for key, var in self.vars.items():
            new[key] = var.get()
        new["fps"] = int(new["fps"])
        choice = new["audio_device"]
        new["audio_device"] = ("" if choice == DEFAULT_AUDIO
                               else self.audio_devices.get(choice, choice))
        return new

    def apply(self):
        new = self._read_widgets()
        problem = config.validate(new)
        if problem:
            messagebox.showerror(APP_NAME, problem)
            return
        restart = (self.engine.running
                   and config.restart_key(new) != config.restart_key(self.settings))
        if restart and self.client and not messagebox.askyesno(
                APP_NAME, "Applying this disconnects the current device. Continue?"):
            return
        self.settings = new
        config.save(new)
        system.set_autostart(self.autostart.get())
        self._update_record_button()
        if restart:
            self.stop()
            self.start()

    def browse(self):
        folder = filedialog.askdirectory(initialdir=self.vars["record_dir"].get())
        if folder:
            self.vars["record_dir"].set(str(Path(folder)))

    # ---- actions --------------------------------------------------------
    def start(self):
        self.wanted = True
        if self.engine.running:
            return
        addresses = local_addresses()
        if not addresses:
            # _watch() starts the engine once the network is up.
            self.status.set("Waiting for the network")
            self.detail.set("The receiver starts as soon as this PC is connected.")
            self.start_button.config(text="Stop")
            return
        problem = config.validate(self.settings)
        try:
            if problem:
                raise ValueError(problem)
            self.engine.start(self.settings)
        except (OSError, ValueError) as error:
            self.wanted = False
            self.status.set("Could not start")
            self.detail.set(str(error))
            self.start_button.config(text="Start")
            return
        self.watchdog.started(addresses)
        self.client = ""
        self.pin_shown = False
        self.recording_note = ""
        self._ready()

    def stop(self):
        self.wanted = False
        self.engine.stop()
        self.client = ""
        self.status.set("Stopped")
        self.detail.set("")
        self.stats.set("")
        self.recording.set("")
        self.start_button.config(text="Start")
        self._set_tray("gray")

    def toggle(self):
        self.stop() if self.wanted else self.start()

    def toggle_record(self):
        """Recording is chosen when the engine starts, so this restarts it."""
        if self.engine.running and self.client and not messagebox.askyesno(
                APP_NAME, "Changing recording disconnects the current device. "
                          "Start screen mirroring again afterwards. Continue?"):
            return
        self.settings["record"] = not self.settings["record"]
        config.save(self.settings)
        self._update_record_button()
        if self.engine.running:
            self.stop()
            self.start()

    def open_recordings(self):
        folder = Path(self.settings["record_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def allow_firewall(self):
        system.request_firewall_rule()
        # The Windows prompt may take a while to answer, so keep checking.
        for seconds in range(3, 91, 3):
            self.root.after(seconds * 1000, self._check_firewall)

    def quit(self):
        self.stopping = True
        self.engine.stop()
        self.tray.stop()
        self.root.destroy()

    # ---- display --------------------------------------------------------
    def _ready(self):
        record = " Recording is on." if self.settings["record"] else ""
        self.status.set("Ready to mirror")
        self.detail.set(f'On your iPhone, iPad or Mac, open Control Center > Screen '
                        f'Mirroring and choose "{self.settings["name"]}".{record}')
        self.stats.set("")
        self.recording.set(self.recording_note)
        self.start_button.config(text="Stop")
        self._set_tray("#2e9e5b")

    def _update_record_button(self):
        self.record_button.config(
            text="Recording: on" if self.settings["record"] else "Recording: off")

    def _check_firewall(self):
        def check():
            allowed = system.firewall_allowed()
            self.tasks.put(self.firewall_bar.grid_remove if allowed
                           else self.firewall_bar.grid)
        threading.Thread(target=check, daemon=True).start()

    def _find_audio_devices(self):
        devices = system.audio_outputs()

        def show():
            self.audio_devices = devices
            self.audio_box.config(values=[DEFAULT_AUDIO, *devices])
            self._show_audio_choice()
        self.tasks.put(show)

    def _append_log(self, line):
        self.log.config(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 500:
            self.log.delete("1.0", "100.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def _handle(self, kind, values):
        if kind == "log":
            self._append_log(values[0])
            self._note_recording(values[0])
        elif kind == "connected":
            model, name = (values + ["", ""])[:2]
            self.client = name or model or "device"
            self.pin_shown = False
            self.status.set(f"Connected: {self.client}")
            self.detail.set(model)
        elif kind == "disconnected" and (self.client or self.pin_shown):
            self.client = ""
            self.pin_shown = False
            self._ready()
        elif kind == "pin":
            self.pin_shown = True
            self.status.set(f"PIN: {values[0]}")
            self.detail.set("Type this PIN on your device.")
            self.root.deiconify()
            self.root.lift()
        elif kind == "video":
            self.video = f"{values[0]} x {values[1]}  {values[2]}"
            if self.settings["picture_fit"] == config.FIT_WINDOW:
                self._shape_window(int(values[0]) / max(int(values[1]), 1))
        elif kind == "stats":
            fps, kbps = values
            self.stats.set(f"{getattr(self, 'video', '')}   {float(fps):.0f} fps   "
                           f"{float(kbps) / 1000:.1f} Mbit/s")
        elif kind == "exited" and values[0] is self.engine.process:
            self.engine.process = None
            if self.watchdog.may_restart_after_crash(time.monotonic()):
                self._append_log(f"Engine exited with code {values[1]}; restarting.")
                self.client = ""
                self.start()
                return
            self.stop()
            self.status.set("The engine stopped unexpectedly")
            self.detail.set(f"Exit code {values[1]}. See the Log tab or {config.LOG_FILE}.")

    def _shape_window(self, aspect, tries=20):
        """The mirror window appears shortly after the picture size is known."""
        if self.stopping or not self.engine.running or aspect <= 0:
            return
        found = videowindow.windows_of(self.engine.process.pid)
        if found:
            for window in found:
                videowindow.shape(window, aspect)
        elif tries:
            self.root.after(250, self._shape_window, aspect, tries - 1)

    def _note_recording(self, line):
        """Show whether a recording really started, from the engine's messages."""
        if "Started recording to:" in line:
            name = line.split("Started recording to:", 1)[1].strip()
            self.recording_note = f"Recording to {name}"
        elif "Stopped recording" in line:
            self.recording_note = ""
        elif "Mux pipeline error" in line:
            self.recording_note = "Recording failed. See the Log tab."
        else:
            return
        self.recording.set(self.recording_note)

    def _show(self):
        self.root.deiconify()
        self.root.lift()

    def _watch(self):
        """Every few seconds: start, or restart, the engine when needed."""
        if self.stopping:
            return
        if self.wanted:
            if not self.engine.running:
                # Waiting for the network. A dead engine is handled by "exited".
                if self.engine.process is None and local_addresses():
                    self.start()
            elif self.watchdog.check(time.time(), local_addresses(),
                                     bool(self.client or self.pin_shown)) == "restart":
                self._append_log("Network changed or PC woke up; restarting.")
                self.engine.stop()
                self.start()
        self.root.after(5000, self._watch)

    def _poll(self):
        if self.stopping:
            return
        if system.show_requested():
            self._show()
        while not self.tasks.empty():
            self.tasks.get()()
        # Bounded so a chatty engine cannot freeze the window.
        for _ in range(200):
            if self.engine.events.empty():
                break
            self._handle(*self.engine.events.get())
        self.root.after(100, self._poll)

    # ---- tray -----------------------------------------------------------
    def _build_tray(self):
        def on_ui(action):
            return lambda *_: self.tasks.put(action)

        menu = pystray.Menu(
            pystray.MenuItem("Open", on_ui(self._show), default=True),
            pystray.MenuItem("Start / stop receiving", on_ui(self.toggle)),
            pystray.MenuItem("Recording", on_ui(self.toggle_record),
                             checked=lambda _: self.settings["record"]),
            pystray.MenuItem("Quit", on_ui(self.quit)))
        self.tray = pystray.Icon(APP_NAME, tray_image("gray"), APP_NAME, menu)
        self.tray.run_detached()

    def _set_tray(self, color):
        self.tray.icon = tray_image(color)

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.engine.stop()


def main():
    if system.already_running():
        system.request_show()
        return
    App().run()
