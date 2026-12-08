"""System tray icon and the global show/hide hotkey.

Both run on their own threads. They never touch Tk widgets directly: every
callback is posted back to the Tk main thread through ``app.post(...)``.
"""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable, Optional

from .config import APP_NAME, COLORS, HOTKEY, HOTKEY_FALLBACK


def _build_tray_image():
    """Draw the tray icon with Pillow so the app ships without image assets."""
    from PIL import Image, ImageDraw

    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 60, 60), radius=16,
                           fill=COLORS["bg"], outline=COLORS["surface_hover"], width=2)
    draw.rounded_rectangle((14, 16, 50, 34), radius=6, fill=COLORS["accent"])
    draw.line((14, 43, 46, 43), fill=COLORS["text_muted"], width=3)
    draw.line((14, 51, 34, 51), fill=COLORS["text_faint"], width=3)
    return image


class TrayController:
    """Windows notification-area icon with a right-click menu."""

    def __init__(self, app: Any, title: str = APP_NAME) -> None:
        self.app = app
        self.title = title
        self.available = False
        self.error: Optional[str] = None
        self._icon = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        try:
            import pystray
        except Exception as exc:  # missing dependency or unsupported platform
            self.error = f"tray icon unavailable ({exc})"
            return False

        try:
            menu = pystray.Menu(
                pystray.MenuItem("Show / hide", lambda *_: self._post(self.app.toggle_visibility),
                                 default=True),
                pystray.MenuItem(
                    "Always on top",
                    lambda *_: self._post(self.app.toggle_pin),
                    checked=lambda item: bool(getattr(self.app, "pinned", False)),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda *_: self._post(self.app.quit_app)),
            )
            self._icon = pystray.Icon("quick_floating_notes", _build_tray_image(), self.title, menu)
            self._thread = threading.Thread(target=self._run, name="qfn-tray", daemon=True)
            self._thread.start()
            self.available = True
            return True
        except Exception as exc:
            self.error = f"tray icon failed to start ({exc})"
            return False

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception:
            traceback.print_exc()
            self.available = False

    def _post(self, function: Callable[..., None]) -> None:
        try:
            self.app.post(function)
        except Exception:
            traceback.print_exc()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
        self.available = False


class HotkeyManager:
    """Registers the global show/hide hotkey, with a fallback combination.

    The ``keyboard`` library installs a low-level keyboard hook. It can fail
    (another app owns the combination, a locked-down machine blocks the hook,
    or Linux without root); in that case the tray icon remains the way in.
    """

    def __init__(
        self,
        callback: Callable[[], None],
        hotkey: str = HOTKEY,
        fallback: str = HOTKEY_FALLBACK,
    ) -> None:
        self.callback = callback
        self.hotkey = hotkey
        self.fallback = fallback
        self.active_hotkey: Optional[str] = None
        self.error: Optional[str] = None
        self._module = None

    def start(self) -> bool:
        try:
            import keyboard  # noqa: F401  (imported lazily so the app opens without it)
        except Exception as exc:
            self.error = f"hotkey needs the 'keyboard' package ({exc})"
            return False

        self._module = keyboard
        for combination in (self.hotkey, self.fallback):
            try:
                keyboard.add_hotkey(combination, self._fire, suppress=False)
                self.active_hotkey = combination
                return True
            except Exception as exc:
                self.error = f"{combination} could not be registered ({exc})"
        return False

    def _fire(self) -> None:
        try:
            self.callback()
        except Exception:
            traceback.print_exc()

    def stop(self) -> None:
        if self._module is not None:
            try:
                self._module.unhook_all_hotkeys()
            except Exception:
                pass
        self.active_hotkey = None
