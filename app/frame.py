"""Move, resize, maximise and minimise the app's frameless window.

The page draws the title bar, so Windows no longer does these itself. Everything
here goes through ctypes, which releases Python's lock while it waits for the
window thread (see bring_to_front in videowindow.py for why that matters).
"""
import ctypes
import threading
import time
from ctypes import wintypes

from .videowindow import _MonitorInfo

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.UINT]
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
_user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HANDLE
_user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
_user32.MonitorFromPoint.restype = wintypes.HANDLE
_user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.GetDpiForWindow.argtypes = [wintypes.HWND]
_user32.GetDpiForWindow.restype = wintypes.UINT

MODES = ("move", "left", "right", "bottom", "bottomleft", "bottomright")
MIN_SIZE = (380, 540)          # at 100% scaling
MOVE_ONLY = 0x0014             # NOZORDER | NOACTIVATE


def _cursor() -> tuple:
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _button_down() -> bool:
    swapped = _user32.GetSystemMetrics(23)                  # SM_SWAPBUTTON
    return bool(_user32.GetAsyncKeyState(2 if swapped else 1) & 0x8000)


def resized(rect: tuple, mode: str, dx: int, dy: int, min_width: int, min_height: int) -> tuple:
    """The new (left, top, width, height) after dragging an edge by (dx, dy)."""
    left, top, width, height = rect
    if mode == "move":
        return left + dx, top + dy, width, height
    if "right" in mode:
        width = max(width + dx, min_width)
    if "left" in mode:
        wider = max(width - dx, min_width)
        left, width = left + width - wider, wider
    if "bottom" in mode:
        height = max(height + dy, min_height)
    return left, top, width, height


class Frame:
    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.restore = None            # the rect to go back to, while maximised
        self._lock = threading.Lock()
        self._dragging = False

    @property
    def maximized(self) -> bool:
        return self.restore is not None

    def allow_minimize(self) -> None:
        """Let a click on the taskbar button minimise a frameless window."""
        style = _user32.GetWindowLongW(self.hwnd, -16)
        wanted = style | 0x00020000 | 0x00080000          # MINIMIZEBOX | SYSMENU
        if wanted != style:
            _user32.SetWindowLongW(self.hwnd, -16, ctypes.c_long(wanted).value)

    def rect(self) -> tuple:
        r = wintypes.RECT()
        _user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def _move(self, rect) -> bool:
        return bool(_user32.SetWindowPos(self.hwnd, None, *rect, MOVE_ONLY))

    def work_area(self, point: tuple = None) -> tuple:
        """The screen without the taskbar."""
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if point is not None:
            mon = _user32.MonitorFromPoint(wintypes.POINT(point[0], point[1]), 2)
        else:
            mon = _user32.MonitorFromWindow(self.hwnd, 2)
        _user32.GetMonitorInfoW(mon, ctypes.byref(info))
        work = info.rcWork
        return work.left, work.top, work.right - work.left, work.bottom - work.top

    def minimize(self) -> None:
        _user32.ShowWindowAsync(self.hwnd, 6)

    def toggle_maximize(self) -> None:
        with self._lock:
            if self._dragging:
                return
            if self.restore:
                if self._move(self.restore):
                    self.restore = None
            else:
                previous = self.rect()
                if self._move(self.work_area()):
                    self.restore = previous

    def drag(self, mode: str, cursor=_cursor, pressed=_button_down, pause=0.008) -> None:
        """Follow the mouse until the button is released."""
        if mode not in MODES:
            return
        with self._lock:
            if self._dragging or (self.restore and mode != "move"):
                return
            self._dragging = True
        try:
            scale = (_user32.GetDpiForWindow(self.hwnd) or 96) / 96
            smallest = [round(side * scale) for side in MIN_SIZE]
            start, rect = cursor(), self.rect()
            moved = False
            while pressed():
                x, y = cursor()
                dx, dy = x - start[0], y - start[1]
                if not moved and abs(dx) < 4 and abs(dy) < 4:
                    time.sleep(pause)
                    continue
                moved = True
                if self.restore:       # dragging a maximised window restores it
                    width, height = self.restore[2:]
                    share = (start[0] - rect[0]) / max(rect[2], 1)
                    rect = (start[0] - round(width * share), rect[1], width, height)
                    self.restore = None
                self._move(resized(rect, mode, dx, dy, *smallest))
                time.sleep(pause)
            # Dropped against the top of the screen: maximise, as Windows does.
            end = cursor()
            if moved and mode == "move":
                work = self.work_area(end)
                if end[1] <= work[1] + 1 and self._move(work):
                    self.restore = rect
        finally:
            with self._lock:
                self._dragging = False
