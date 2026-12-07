"""Window handling: shape and label the mirror window, raise the app's own."""
import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
SWP_NOZORDER_NOACTIVATE = 0x0004 | 0x0010
SWP_ASYNC_NOZORDER_NOACTIVATE = SWP_NOZORDER_NOACTIVATE | 0x4000
MONITOR_DEFAULTTONEAREST = 2
FILL = 0.9  # share of the monitor's work area the window may cover
PIP_BOX = (0.28, 0.40)      # picture in picture: largest share of width, height
PIP_MARGIN = 16
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
# Posted to the other program's window, so a busy engine cannot block the app.
SWP_PIP = 0x0010 | 0x4000                       # NOACTIVATE | ASYNCWINDOWPOS


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class _WindowPlacement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT),
                ("showCmd", wintypes.UINT), ("ptMinPosition", wintypes.POINT),
                ("ptMaxPosition", wintypes.POINT), ("rcNormalPosition", wintypes.RECT)]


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
_user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_WindowPlacement)]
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
            handle = _user32.LoadImageW(None, icon_file, 1, side, side, 0x10)
            if handle:
                _icons[icon_file, side] = handle
        icon = _icons.get((icon_file, side))
        if icon:
            _send(hwnd, 0x0080, which, icon)
    _send(hwnd, 0x000C, 0, ctypes.cast(ctypes.c_wchar_p(title), ctypes.c_void_p))  # WM_SETTEXT


def fitted_size(aspect: float, max_width: int, max_height: int) -> tuple:
    """The largest (width, height) with this aspect ratio inside the limits."""
    if aspect <= 0 or max_width <= 0 or max_height <= 0:
        return 0, 0
    if max_width / max_height > aspect:
        return max(1, round(max_height * aspect)), max_height
    return max_width, max(1, round(max_width / aspect))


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
    """Resize and centre one window. Maximised, minimised and full-screen ones are left alone."""
    if aspect <= 0 or _user32.IsIconic(hwnd) or _user32.IsZoomed(hwnd) or not _framed(hwnd):
        return False
    outer, client = wintypes.RECT(), wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(outer)):
        return False
    if not _user32.GetClientRect(hwnd, ctypes.byref(client)):
        return False
    frame_width = max(0, outer.right - outer.left - client.right)
    frame_height = max(0, outer.bottom - outer.top - client.bottom)
    monitor = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    mon = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not mon or not _user32.GetMonitorInfoW(mon, ctypes.byref(monitor)):
        return False
    work = monitor.rcWork
    max_w = int((work.right - work.left) * FILL) - frame_width
    max_h = int((work.bottom - work.top) * FILL) - frame_height
    width, height = fitted_size(aspect, max_w, max_h)
    if width <= 0 or height <= 0:
        return False
    width, height = width + frame_width, height + frame_height
    return bool(_user32.SetWindowPos(
        hwnd, None, (work.left + work.right - width) // 2,
        (work.top + work.bottom - height) // 2, width, height, SWP_ASYNC_NOZORDER_NOACTIVATE))


def _framed(hwnd) -> bool:
    """False for a full-screen window, which has no title bar."""
    return _user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION


def window_rect(hwnd) -> tuple:
    """(left, top, width, height)"""
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return 0, 0, 0, 0
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def window_state(hwnd) -> tuple:
    """Return ((left, top, width, height), maximized) in screen coordinates."""
    maximized = bool(_user32.IsZoomed(hwnd))
    if maximized:
        placement = _WindowPlacement(length=ctypes.sizeof(_WindowPlacement))
        if _user32.GetWindowPlacement(hwnd, ctypes.byref(placement)):
            r = placement.rcNormalPosition
            info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
            mon = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            if mon and _user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                dx = info.rcWork.left - info.rcMonitor.left
                dy = info.rcWork.top - info.rcMonitor.top
                return (r.left + dx, r.top + dy, r.right - r.left, r.bottom - r.top), True
            return (r.left, r.top, r.right - r.left, r.bottom - r.top), True
    return window_rect(hwnd), maximized


def is_topmost(hwnd) -> bool:
    return bool(_user32.GetWindowLongW(hwnd, -20) & 0x8)      # WS_EX_TOPMOST


def keep_on_top(hwnd) -> None:
    if _framed(hwnd) and not _user32.IsIconic(hwnd):
        _user32.SetWindowPos(hwnd, wintypes.HWND(HWND_TOPMOST), 0, 0, 0, 0,
                             SWP_PIP | 0x0001 | 0x0002)      # keep size and place


def picture_in_picture(hwnd, aspect: float = 0) -> bool:
    """Small, bottom right, above other windows. Not while full screen or minimised.

    aspect 0 keeps the window's present shape.
    """
    if not _framed(hwnd) or _user32.IsIconic(hwnd):
        return False
    if _user32.IsZoomed(hwnd):
        _user32.ShowWindowAsync(hwnd, 4)                     # SW_SHOWNOACTIVATE
    outer, client = wintypes.RECT(), wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(outer)):
        return False
    if not _user32.GetClientRect(hwnd, ctypes.byref(client)):
        return False
    frame_width = max(0, outer.right - outer.left - client.right)
    frame_height = max(0, outer.bottom - outer.top - client.bottom)
    monitor = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    mon = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not mon or not _user32.GetMonitorInfoW(mon, ctypes.byref(monitor)):
        return False
    work = monitor.rcWork
    fallback_aspect = (client.right / client.bottom) if client.right > 0 and client.bottom > 0 else 16 / 9
    width, height = fitted_size(aspect if aspect > 0 else fallback_aspect,
                                int((work.right - work.left) * PIP_BOX[0]),
                                int((work.bottom - work.top) * PIP_BOX[1]))
    if width <= 0 or height <= 0:
        return False
    width, height = width + frame_width, height + frame_height
    return bool(_user32.SetWindowPos(
        hwnd, wintypes.HWND(HWND_TOPMOST), work.right - width - PIP_MARGIN,
        work.bottom - height - PIP_MARGIN, width, height, SWP_PIP))


def leave_picture_in_picture(hwnd, state) -> None:
    """Back to an ordinary window where it was before."""
    if not _framed(hwnd):
        # Full-screen window: only clear topmost without disturbing its geometry.
        _user32.SetWindowPos(hwnd, wintypes.HWND(HWND_NOTOPMOST), 0, 0, 0, 0,
                             SWP_PIP | 0x0001 | 0x0002)
        return
    if isinstance(state, tuple) and len(state) == 2 and isinstance(state[0], tuple):
        rect, maximized = state
    else:
        rect, maximized = state, False
    if rect and rect[2] > 0 and rect[3] > 0:
        _user32.SetWindowPos(hwnd, wintypes.HWND(HWND_NOTOPMOST), *rect, SWP_PIP)
    else:
        _user32.SetWindowPos(hwnd, wintypes.HWND(HWND_NOTOPMOST), 0, 0, 0, 0,
                             SWP_PIP | 0x0001 | 0x0002)
    if maximized:
        _user32.ShowWindowAsync(hwnd, 3)                     # SW_MAXIMIZE
