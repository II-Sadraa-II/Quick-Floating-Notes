"""Thin, defensive wrappers around Windows-only niceties.

Every function here is best-effort: if the OS or the Python build does not
support it, it quietly does nothing so the app keeps working.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, Tuple


def _root_hwnd(window: Any) -> int:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    hwnd = user32.GetAncestor(window.winfo_id(), 2)  # GA_ROOT
    return int(hwnd or window.winfo_id())


def _hex_to_colorref(hex_color: str) -> int:
    """Convert ``#RRGGBB`` to Win32 COLORREF (``0x00BBGGRR``)."""
    clean = str(hex_color).strip().lstrip("#")
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_rounded_corners(window: Any) -> bool:
    """Ask Windows 11 to round the window corners (DWMWA_WINDOW_CORNER_PREFERENCE)."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        hwnd = _root_hwnd(window)
        preference = ctypes.c_int(2)  # DWMWCP_ROUND
        result = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
        return result == 0
    except Exception:
        return False


def apply_immersive_dark_mode(window: Any, dark: bool = True) -> bool:
    """Sync Windows 11 DWM dark-mode attribute with the active theme."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        hwnd = _root_hwnd(window)
        val = ctypes.c_int(1 if dark else 0)
        result = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            20,  # DWMWA_USE_IMMERSIVE_DARK_MODE
            ctypes.byref(val),
            ctypes.sizeof(val),
        )
        return result == 0
    except Exception:
        return False


def enable_drop_shadow(window: Any) -> bool:
    """Enable native Win32 class drop shadow on borderless Tk windows."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = _root_hwnd(window)
        gcl_style = -26
        cs_dropshadow = 0x00020000
        get_cls = getattr(user32, "GetClassLongPtrW", user32.GetClassLongW)
        set_cls = getattr(user32, "SetClassLongPtrW", user32.SetClassLongW)
        style = get_cls(hwnd, gcl_style)
        set_cls(hwnd, gcl_style, style | cs_dropshadow)
        return True
    except Exception:
        return False


def apply_dwm_border_color(window: Any, hex_color: str) -> bool:
    """Tint the Windows 11 DWM border to match the active theme glow."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        hwnd = _root_hwnd(window)
        colorref = ctypes.c_uint32(_hex_to_colorref(hex_color))
        result = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            34,  # DWMWA_BORDER_COLOR
            ctypes.byref(colorref),
            ctypes.sizeof(colorref),
        )
        return result == 0
    except Exception:
        return False


def set_click_through(window: Any, enabled: bool) -> bool:
    """Toggle Win32 ``WS_EX_TRANSPARENT`` so mouse input passes through the window."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = _root_hwnd(window)
        gwl_exstyle = -20
        ws_ex_layered = 0x00080000
        ws_ex_transparent = 0x00000020

        style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        if enabled:
            new_style = style | ws_ex_layered | ws_ex_transparent
        else:
            new_style = style & ~ws_ex_transparent
        user32.SetWindowLongW(hwnd, gwl_exstyle, new_style)
        return True
    except Exception:
        return False


def get_virtual_screen_bounds(window: Any) -> Tuple[int, int, int, int]:
    """Return ``(left, top, width, height)`` spanning all connected monitors."""
    if os.name == "nt":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            left = int(user32.GetSystemMetrics(76))
            top = int(user32.GetSystemMetrics(77))
            width = int(user32.GetSystemMetrics(78))
            height = int(user32.GetSystemMetrics(79))
            if width > 0 and height > 0:
                return left, top, width, height
        except Exception:
            pass
    return 0, 0, int(window.winfo_screenwidth()), int(window.winfo_screenheight())


def get_monitor_work_area(window: Any, x: int, y: int) -> Tuple[int, int, int, int]:
    """Return ``(left, top, right, bottom)`` of the monitor work area at ``(x, y)``."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            user32 = ctypes.windll.user32
            pt = wintypes.POINT(int(x), int(y))
            monitor = user32.MonitorFromPoint(pt, 2)
            if monitor:
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    work = info.rcWork
                    return int(work.left), int(work.top), int(work.right), int(work.bottom)
        except Exception:
            pass
    return 0, 0, int(window.winfo_screenwidth()), int(window.winfo_screenheight())


def open_folder(path: Path) -> bool:
    """Open ``path`` in the OS file manager without raising."""
    try:
        resolved = Path(path)
        resolved.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(resolved))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(resolved)])
        return True
    except Exception:
        return False


def hide_console_window() -> None:
    """Hide the console window that python.exe may show."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        hwnd = kernel32.GetConsoleWindow()
        if hwnd:
            user32.ShowWindow(hwnd, 0)
    except Exception:
        pass
