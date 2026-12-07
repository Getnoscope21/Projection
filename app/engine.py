"""Run uxplay as a child process and turn its output into events.

Lines starting with "@" come from our patch to the engine (see engine/UxPlay,
`git diff`): @connected, @disconnected, @pin, @video, @stats.
"""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from . import config

NO_WINDOW = subprocess.CREATE_NO_WINDOW
LOG_LIMIT = 1_000_000  # bytes before engine.log is rotated


def send_ctrl_c(pid: int) -> None:
    """Send Ctrl+C to the engine's hidden console, so it shuts down cleanly and
    finishes any recording. Only call this in a throwaway process."""
    kernel32 = ctypes.windll.kernel32
    kernel32.FreeConsole()
    if kernel32.AttachConsole(pid):
        kernel32.SetConsoleCtrlHandler(None, True)
        kernel32.GenerateConsoleCtrlEvent(0, 0)


def ctrl_c_command(pid: int) -> list:
    """How to run send_ctrl_c() in a process of its own."""
    if config.FROZEN:
        return [sys.executable, "--ctrl-c", str(pid)]     # handled by run.pyw
    python = Path(sys.executable).with_name("python.exe")
    return [str(python), str(config.ROOT / "run.pyw"), "--ctrl-c", str(pid)]


def environment() -> dict:
    windows = os.environ.get("SystemRoot", r"C:\Windows")
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(
        [str(config.ENGINE_BIN), windows + r"\System32", windows])
    env["GST_PLUGIN_SYSTEM_PATH_1_0"] = str(config.ENGINE_BIN.parent / "lib" / "gstreamer-1.0")
    env["GST_PLUGIN_SCANNER_1_0"] = str(
        config.ENGINE_BIN.parent / "libexec" / "gstreamer-1.0" / "gst-plugin-scanner.exe")
    env["GST_REGISTRY_1_0"] = str(config.DATA_DIR / "gstreamer-registry.bin")
    env.pop("UXPLAYRC", None)
    # The engine aborts with -hls (YouTube) if no language is set, as on Windows.
    env.setdefault("LANG", "en_US.UTF-8")
    return env


class _JobLimits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION"""
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kill_on_exit_job():
    """A job object that makes Windows end the engine if this app dies."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    limits = _JobLimits(LimitFlags=0x2000)  # KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    return lambda process: kernel32.AssignProcessToJobObject(job, int(process._handle))


_tie_to_app = _kill_on_exit_job()


class Engine:
    """Events are put on self.events as (process, kind, [values]) tuples."""

    def __init__(self):
        self.events = queue.Queue()
        self.process = None

    @property
    def running(self) -> bool:
        process = self.process
        return process is not None and process.poll() is None

    @property
    def pid(self):
        process = self.process
        return process.pid if process is not None and process.poll() is None else None

    def start(self, settings: dict) -> None:
        if self.running:
            return
        if not config.ENGINE_EXE.exists():
            raise FileNotFoundError(
                "The AirPlay engine is not built yet. Run setup.cmd first.")
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        # An empty startup file stops a stray ~/.uxplayrc changing our options.
        rc_file = config.DATA_DIR / "uxplayrc"
        rc_file.touch()
        cwd = config.DATA_DIR
        if settings["record"]:
            cwd = Path(settings["record_dir"])
            cwd.mkdir(parents=True, exist_ok=True)
        command = [str(config.ENGINE_EXE), "-rc", str(rc_file),
                   *config.engine_args(settings)]
        self.process = subprocess.Popen(
            command, cwd=cwd, env=environment(), creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT)
        _tie_to_app(self.process)
        threading.Thread(target=self._read, args=(self.process,), daemon=True).start()

    def _read(self, process) -> None:
        # Appended, so the log of a run that failed survives the restart.
        log = None
        try:
            if config.LOG_FILE.exists() and config.LOG_FILE.stat().st_size > LOG_LIMIT:
                os.replace(config.LOG_FILE, config.LOG_FILE.with_suffix(".old.log"))
            log = config.LOG_FILE.open("a", encoding="utf-8")
            log.write(time.strftime("\n=== Engine started %Y-%m-%d %H:%M:%S ===\n"))
            log.flush()
        except OSError:
            if log is not None:
                try:
                    log.close()
                except OSError:
                    pass
                log = None

        def write_log(text: str) -> None:
            nonlocal log
            if log is None:
                return
            try:
                log.write(text + "\n")
                log.flush()
            except OSError:
                try:
                    log.close()
                except OSError:
                    pass
                log = None

        try:
            for raw in process.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if line.startswith("@"):
                    kind, *values = line[1:].split("\t")
                    if kind != "stats":
                        write_log(line)
                    self.events.put((process, kind, values))
                    continue
                write_log(line)
                self.events.put((process, "log", [line]))
        finally:
            if log is not None:
                try:
                    log.close()
                except OSError:
                    pass
            try:
                code = process.wait()
            except OSError:
                code = -1
            self.events.put((process, "exited", [code]))

    def stop(self) -> None:
        process, self.process = self.process, None
        if process is None or process.poll() is not None:
            return
        try:
            subprocess.run(ctrl_c_command(process.pid),
                           creationflags=NO_WINDOW, timeout=15)
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
