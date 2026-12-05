"""Window handling: shape and label the mirror window, raise the app's own."""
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


_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]


def bring_to_front(hwnd) -> None:
    """Restore a window if minimised and raise it above the others, once.

    Do not use pywebview's on_top for this: set from another thread it holds
    Python's lock while waiting for the window thread, which is itself waiting
    for that lock, and the app stops responding. ctypes releases the lock.
    """
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)                     # SW_RESTORE
    stay_put = 0x0001 | 0x0002                          # keep size and position
    _user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, stay_put)  # topmost
    _user32.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, stay_put)  # not
    _user32.SetForegroundWindow(hwnd)


_user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                        ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
                                        ctypes.POINTER(ctypes.c_size_t)]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
_user32.LoadImageW.restype = wintypes.HANDLE
_icons = {}


def device_label(name: str, model: str) -> str:
    """The device's own name, else what kind of device it is, else "Device"."""
    if name.strip():
        return name.strip()
    for kind in ("iPad", "iPhone", "iPod"):
        if model.startswith(kind):
            return kind
    return "Mac" if "Mac" in model else "Device"


def title_of(hwnd) -> str:
    text = ctypes.create_unicode_buffer(256)
    _user32.GetWindowTextW(hwnd, text, len(text))
    return text.value


def _send(hwnd, message: int, wparam: int, lparam) -> int:
    """SendMessage that gives up if the other program is not responding."""
    result = ctypes.c_size_t()
    _user32.SendMessageTimeoutW(hwnd, message, wparam, lparam, 0x0002, 500,  # ABORTIFHUNG
                                ctypes.byref(result))
    return result.value


def label(hwnd, title: str, icon_file: str) -> None:
    """Give the engine's window a proper title and icon. Does nothing if done."""
    if title_of(hwnd) == title:
        return
    # WM_SETICON: small icon for the title bar, big one for the taskbar.
    for which, metric in ((0, 49), (1, 11)):            # SM_CXSMICON, SM_CXICON
        side = _user32.GetSystemMetrics(metric)
        if (icon_file, side) not in _icons:             # image icon, from file
            _icons[icon_file, side] = _user32.LoadImageW(None, icon_file, 1, side, side, 0x10)
        _send(hwnd, 0x0080, which, _icons[icon_file, side])
    _send(hwnd, 0x000C, 0, ctypes.cast(ctypes.c_wchar_p(title), ctypes.c_void_p))  # WM_SETTEXT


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
