"""System tray icon and the global show/hide hotkey.

Both run on their own threads. They never touch Tk widgets directly: every
callback is posted back to the Tk main thread through ``app.post(...)``.
"""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable, Optional

from .config import APP_NAME, COLORS, HOTKEY, HOTKEY_FALLBACK, data_dir, theme_keys, theme_label
from .platform_utils import open_folder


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
            theme_items = [
                pystray.MenuItem(
                    theme_label(key),
                    lambda _icon, _item, k=key: self._post(self.app.set_theme, k),
                    checked=lambda _item, k=key: getattr(self.app, "theme_key", "") == k,
                    radio=True,
                )
                for key in theme_keys()
            ]
            menu = pystray.Menu(
                pystray.MenuItem(
                    "Show / hide",
                    lambda *_: self._post(self.app.toggle_visibility),
                    default=True,
                ),
                pystray.MenuItem(
                    "Command palette",
                    lambda *_: self._post(self.app.open_palette_from_tray),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Always on top",
                    lambda *_: self._post(self.app.toggle_pin),
                    checked=lambda _item: bool(getattr(self.app, "pinned", False)),
                ),
                pystray.MenuItem(
                    "Ghost mode (click-through)",
                    lambda *_: self._post(self.app.toggle_ghost_mode),
                    checked=lambda _item: bool(getattr(self.app, "ghost_mode", False)),
                ),
                pystray.MenuItem("Theme", pystray.Menu(*theme_items)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Open data folder",
                    lambda *_: open_folder(data_dir()),
                ),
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

    def refresh_icon(self) -> None:
        """Redraw the tray icon after a theme change."""
        if self._icon is not None and self.available:
            try:
                self._icon.icon = _build_tray_image()
            except Exception:
                pass

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception:
            traceback.print_exc()
            self.available = False

    def _post(self, function: Callable[..., None], *args: Any) -> None:
        try:
            self.app.post(function, *args)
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
    """Registers the global show/hide hotkey, with a fallback combination."""

    def __init__(
        self,
        callback: Callable[[], None],
        hotkey: str = HOTKEY,
        fallback: str = HOTKEY_FALLBACK,
        extra_hotkeys: Optional[dict] = None,
    ) -> None:
        self.callback = callback
        self.hotkey = hotkey
        self.fallback = fallback
        self.extra_hotkeys = extra_hotkeys or {}
        self.active_hotkey: Optional[str] = None
        self.error: Optional[str] = None
        self._module = None

    def start(self) -> bool:
        try:
            import keyboard  # noqa: F401
        except Exception as exc:
            self.error = f"hotkey needs the 'keyboard' package ({exc})"
            return False

        self._module = keyboard
        registered = False
        for combination in (self.hotkey, self.fallback):
            try:
                keyboard.add_hotkey(combination, lambda: self._fire(self.callback), suppress=False)
                self.active_hotkey = combination
                registered = True
                break
            except Exception as exc:
                self.error = f"{combination} could not be registered ({exc})"

        for combo, cb in self.extra_hotkeys.items():
            try:
                keyboard.add_hotkey(combo, lambda f=cb: self._fire(f), suppress=False)
            except Exception:
                pass

        return registered

    def _fire(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            traceback.print_exc()

    def stop(self) -> None:
        if self._module is not None:
            try:
                self._module.unhook_all_hotkeys()
            except Exception:
                pass
        self.active_hotkey = None
