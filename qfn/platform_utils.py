"""Thin, defensive wrappers around Windows-only niceties.

Every function here is best-effort: if the OS or the Python build does not
support it, it quietly does nothing so the app keeps working.
"""

from __future__ import annotations

import os
from typing import Any


def apply_rounded_corners(window: Any) -> bool:
    """Ask Windows 11 to round the window corners (DWMWA_WINDOW_CORNER_PREFERENCE).

    Returns False on Windows 10 or any other OS, where the window simply keeps
    square corners. Never raises.
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]

        hwnd = user32.GetAncestor(window.winfo_id(), 2)  # GA_ROOT
        if not hwnd:
            hwnd = window.winfo_id()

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


def hide_console_window() -> None:
    """Hide the console window that python.exe may show (useful when launched from a shortcut).

    No-op when the app already runs under pythonw.exe.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        hwnd = kernel32.GetConsoleWindow()
        if hwnd:
            user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass
