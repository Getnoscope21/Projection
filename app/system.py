"""Windows integration: single instance, autostart, firewall, audio outputs."""
import ctypes
import os
import re
import subprocess
import sys
import winreg
from ctypes import wintypes
from pathlib import Path

from . import APP_NAME, config
from .engine import NO_WINDOW, environment

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.SetEvent.argtypes = [wintypes.HANDLE]
_show_event = None

# Succeeds if a rule lets the engine accept connections on the current network
# type and none blocks it. Rules made by Windows' own prompt count too.
FIREWALL_CHECK = r"""
$p = New-Object -ComObject HNetCfg.FwPolicy2
$rules = @($p.Rules | Where-Object {
    $_.ApplicationName -eq $env:ENGINE_EXE -and $_.Direction -eq 1 -and
    $_.Enabled -and ($_.Profiles -band $p.CurrentProfileTypes) })
if (($rules | Where-Object Action -eq 1) -and -not ($rules | Where-Object Action -eq 0)) { exit 0 }
exit 1
"""


def already_running() -> bool:
    global _show_event
    _kernel32.CreateMutexW(None, False, "Local\\MirrorReceiverApp")
    exists = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    _show_event = _kernel32.CreateEventW(None, False, False, "Local\\MirrorReceiverShow")
    return exists


def request_show() -> None:
    """Ask the copy that is already running to show its window."""
    _kernel32.SetEvent(_show_event)


def show_requested() -> bool:
    return bool(_show_event) and _kernel32.WaitForSingleObject(_show_event, 0) == 0


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            if config.FROZEN:
                command = f'"{sys.executable}"'
            else:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                command = f'"{pythonw}" "{config.ROOT / "run.pyw"}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def refresh_autostart() -> None:
    """Point "Start with Windows" at the installed app, not an older copy."""
    if config.FROZEN and autostart_enabled():
        set_autostart(True)


def firewall_allowed() -> bool:
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", FIREWALL_CHECK],
        env=dict(os.environ, ENGINE_EXE=str(config.ENGINE_EXE)),
        capture_output=True, creationflags=NO_WINDOW)
    return result.returncode == 0


def request_firewall_rule() -> None:
    """Run tools/allow_firewall.ps1 as administrator (shows a UAC prompt)."""
    script = config.ROOT / "tools" / "allow_firewall.ps1"
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", "powershell.exe",
        f'-NoProfile -ExecutionPolicy Bypass -File "{script}" '
        f'-Program "{config.ENGINE_EXE}"', None, 0)


def audio_outputs() -> dict:
    """Return {device name: wasapi2 device id} for the PC's audio outputs."""
    monitor = config.ENGINE_BIN / "gst-device-monitor-1.0.exe"
    try:
        result = subprocess.run(
            [str(monitor), "Audio/Sink"], capture_output=True, timeout=20,
            env=environment(), creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    text = result.stdout.decode("utf-8", errors="replace")
    devices = {}
    for block in text.split("Device found:")[1:]:
        name = re.search(r"^\s*name\s*:\s*(.+?)\s*$", block, re.MULTILINE)
        device = re.search(r'wasapi2sink device="?(.+?)"?\s*$', block, re.MULTILINE)
        if name and device and not name.group(1).startswith("Default Audio"):
            # The tool prints a shell-escaped value; undo the escaping.
            devices[name.group(1)] = re.sub(r"\\(.)", r"\1", device.group(1))
    return devices
