"""Shape the engine's mirror window to the picture, so there are no black bars."""
import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
SWP_NOZORDER_NOACTIVATE = 0x0004 | 0x0010
MONITOR_DEFAULTTONEAREST = 2
FILL = 0.9  # share of the monitor's work area the window may cover


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


_user32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsZoomed.argtypes = [wintypes.HWND]
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HANDLE
_user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.UINT]


def fitted_size(aspect: float, max_width: int, max_height: int) -> tuple:
    """The largest (width, height) with this aspect ratio inside the limits."""
    if max_width / max_height > aspect:
        return round(max_height * aspect), max_height
    return max_width, round(max_width / aspect)


def windows_of(pid: int, visible_only: bool = True) -> list:
    found = []

    def visit(hwnd, _):
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        client = wintypes.RECT()
        _user32.GetClientRect(hwnd, ctypes.byref(client))
        if (owner.value == pid and client.right > 100 and client.bottom > 100
                and (not visible_only or _user32.IsWindowVisible(hwnd))):
            found.append(hwnd)
        return True

    _user32.EnumWindows(_ENUM(visit), 0)
    return found


def shape(hwnd, aspect: float) -> bool:
    """Resize and centre one window. Maximised and full-screen ones are left alone."""
    if _user32.IsZoomed(hwnd) or _user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION != WS_CAPTION:
        return False
    outer, client = wintypes.RECT(), wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(outer))
    _user32.GetClientRect(hwnd, ctypes.byref(client))
    frame_width = outer.right - outer.left - client.right
    frame_height = outer.bottom - outer.top - client.bottom
    monitor = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST),
                            ctypes.byref(monitor))
    work = monitor.rcWork
    width, height = fitted_size(aspect,
                                int((work.right - work.left) * FILL) - frame_width,
                                int((work.bottom - work.top) * FILL) - frame_height)
    width, height = width + frame_width, height + frame_height
    return bool(_user32.SetWindowPos(
        hwnd, None, (work.left + work.right - width) // 2,
        (work.top + work.bottom - height) // 2, width, height, SWP_NOZORDER_NOACTIVATE))
