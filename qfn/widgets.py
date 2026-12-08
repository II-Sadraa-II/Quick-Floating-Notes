"""Small reusable UI pieces: vector icon buttons, confirm buttons, toast.

Icons are drawn with canvas primitives instead of emoji or an icon font, so
nothing depends on which glyphs a machine happens to have installed.

Motion: hover states fade in and out through :class:`qfn.anim.Tween` instead of
snapping, and the toast slides up from the bottom edge of the window.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from .anim import Tween, ease_out_cubic, ease_out_quad, lerp, mix
from .config import COLORS, FONT_FAMILY


def round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
               radius: float, **kwargs) -> int:
    """Draw a rounded rectangle on a canvas (Tk has no native one)."""
    points = [
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def _draw_close(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_line(9, 9, 17, 17, fill=color, width=1.7, capstyle="round")
    canvas.create_line(17, 9, 9, 17, fill=color, width=1.7, capstyle="round")


def _draw_minimize(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_line(9, 13.5, 17, 13.5, fill=color, width=1.7, capstyle="round")


def _draw_expand(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """Chevron up: restore the window from its collapsed bar."""
    canvas.create_line(9, 14.5, 13, 10, 17, 14.5, fill=color, width=1.7,
                       capstyle="round", joinstyle="round")


def _draw_size(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """A 2x2 grid of dots: the size preset picker."""
    for x, y in ((7.5, 7.5), (14.0, 7.5), (7.5, 14.0), (14.0, 14.0)):
        round_rect(canvas, x, y, x + 4.8, y + 4.8, 1.6, fill=color, outline="")


def _draw_pin(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_oval(
        9, 5.5, 17, 13.5, outline=color, width=1.6,
        fill=color if active else "",
    )
    canvas.create_line(13, 13.5, 13, 19, fill=color, width=1.7, capstyle="round")


def _draw_copy(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_rectangle(11, 6.5, 19, 14.5, outline=color, width=1.5)
    canvas.create_rectangle(7, 10.5, 15, 18.5, outline=color, width=1.5)


def _draw_plus(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_line(13, 8.5, 13, 17.5, fill=color, width=1.7, capstyle="round")
    canvas.create_line(8.5, 13, 17.5, 13, fill=color, width=1.7, capstyle="round")


def _draw_trash(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_line(7.5, 9.5, 18.5, 9.5, fill=color, width=1.5, capstyle="round")
    canvas.create_line(11, 6.5, 15, 6.5, fill=color, width=1.5, capstyle="round")
    canvas.create_line(9.5, 9.5, 10.3, 18.5, fill=color, width=1.5, capstyle="round")
    canvas.create_line(16.5, 9.5, 15.7, 18.5, fill=color, width=1.5, capstyle="round")
    canvas.create_line(10.3, 18.5, 15.7, 18.5, fill=color, width=1.5, capstyle="round")


def _draw_check(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    canvas.create_line(8.5, 13, 11.8, 16.3, 17.5, 9.3, fill=color, width=2,
                       capstyle="round", joinstyle="round")


_DRAWERS = {
    "close": _draw_close,
    "minimize": _draw_minimize,
    "expand": _draw_expand,
    "size": _draw_size,
    "pin": _draw_pin,
    "copy": _draw_copy,
    "plus": _draw_plus,
    "trash": _draw_trash,
    "check": _draw_check,
}


class IconButton(tk.Canvas):
    """A frameless icon button with hover and active (toggled) states.

    Hover and active changes are animated, so the highlight grows into place
    instead of appearing as a hard step.
    """

    HOVER_MS = 110

    def __init__(
        self,
        master: tk.Misc,
        icon: str,
        command: Callable[[], None],
        *,
        size: int = 26,
        bg: str = COLORS["bg"],
        fg: str = COLORS["text_muted"],
        hover_bg: str = COLORS["surface"],
        hover_fg: str = COLORS["text"],
        active_fg: str = COLORS["accent"],
        active: bool = False,
        **kwargs,
    ) -> None:
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2", **kwargs)
        self._icon = icon if icon in _DRAWERS else "check"
        self._command = command
        self._size = size
        self._bg = bg
        self._fg = fg
        self._hover_bg = hover_bg
        self._hover_fg = hover_fg
        self._active_fg = active_fg
        self._active = bool(active)
        self._ease = 0.0  # 0 = idle, 1 = fully hovered
        self._tween: Optional[Tween] = None

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._paint()

    # ------------------------------------------------------------------ paint
    def _paint(self) -> None:
        self.delete("all")
        ease = self._ease
        if self._active:
            fill = mix(self._bg, COLORS["accent_soft"], min(1.0, 0.45 + 0.55 * ease))
            round_rect(self, 1, 1, self._size - 1, self._size - 1, 7,
                       fill=fill, outline="")
        elif ease > 0.02:
            round_rect(self, 1, 1, self._size - 1, self._size - 1, 7,
                       fill=mix(self._bg, self._hover_bg, ease), outline="")

        if self._active:
            color = self._active_fg
        else:
            color = mix(self._fg, self._hover_fg, ease)
        _DRAWERS[self._icon](self, color, self._active, self._size)

    # ------------------------------------------------------------------ state
    def set_active(self, active: bool) -> None:
        """Toggle the highlighted state (used by the pin button)."""
        active = bool(active)
        if active != self._active:
            self._active = active
            self._paint()

    def set_icon(self, icon: str) -> None:
        """Swap the glyph, e.g. minimize <-> expand, without rebuilding the button."""
        icon = icon if icon in _DRAWERS else self._icon
        if icon != self._icon:
            self._icon = icon
            self._paint()

    @property
    def is_active(self) -> bool:
        return self._active

    # ------------------------------------------------------------- hover fade
    def _animate_ease(self, target: float) -> None:
        start = self._ease
        if self._tween is not None:
            self._tween.cancel()
            self._tween = None
        if abs(target - start) < 0.01:
            self._ease = target
            self._paint()
            return
        self._tween = Tween(
            self, self.HOVER_MS,
            lambda t: self._set_ease(lerp(start, target, t)),
            ease=ease_out_quad,
        )

    def _set_ease(self, value: float) -> None:
        self._ease = value
        self._paint()

    # ------------------------------------------------------------------ events
    def _on_enter(self, _event=None) -> None:
        self._animate_ease(1.0)

    def _on_leave(self, _event=None) -> None:
        self._animate_ease(0.0)

    def _on_press(self, _event=None) -> None:
        """Pressed state is intentionally subtle: no visual jump."""
        return

    def _on_release(self, event=None) -> None:
        # Only fire when the pointer is still inside the button (standard behaviour).
        if event is not None and not (0 <= event.x <= self._size and 0 <= event.y <= self._size):
            return
        try:
            self._command()
        except Exception as exc:  # a broken callback must not kill the UI loop
            print(f"IconButton callback failed: {exc}")


class ConfirmButton(ctk.CTkButton):
    """A small text button that needs two clicks, so nothing is wiped by accident."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        command: Callable[[], None],
        *,
        confirm_text: str = "Sure?",
        confirm_ms: int = 2600,
        width: int = 58,
        **kwargs,
    ) -> None:
        super().__init__(
            master,
            text=text,
            width=width,
            height=24,
            corner_radius=7,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            **kwargs,
        )
        self._idle_text = text
        self._confirm_text = confirm_text
        self._confirm_ms = confirm_ms
        self._action = command
        self._armed = False
        self._reset_job: Optional[str] = None
        self.configure(command=self._on_click)

    def _on_click(self) -> None:
        if not self._armed:
            self._armed = True
            self.configure(text=self._confirm_text, fg_color=COLORS["danger"],
                           hover_color=COLORS["danger_hover"], text_color=COLORS["text"])
            self._reset_job = self.after(self._confirm_ms, self.disarm)
            return
        self.disarm()
        try:
            self._action()
        except Exception as exc:
            print(f"ConfirmButton action failed: {exc}")

    def disarm(self) -> None:
        if self._reset_job is not None:
            try:
                self.after_cancel(self._reset_job)
            except Exception:
                pass
            self._reset_job = None
        self._armed = False
        self.configure(text=self._idle_text, fg_color=COLORS["surface"],
                       hover_color=COLORS["surface_hover"], text_color=COLORS["text_muted"])


class Toast:
    """A short-lived status pill at the bottom of the window ("Copied!").

    It slides up and fades in, then slides away again, so a message never
    appears as a hard flash.
    """

    REST_Y = -16
    HIDDEN_Y = -4

    def __init__(self, host: tk.Misc) -> None:
        self._host = host
        self._job: Optional[str] = None
        self._slide: Optional[Tween] = None
        self._label = ctk.CTkLabel(
            host,
            text="",
            fg_color=COLORS["surface_hover"],
            corner_radius=9,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            height=26,
        )

    def show(self, text: str, ms: int = 1800) -> None:
        self._label.configure(text=text)
        if self._job is not None:
            try:
                self._host.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._place(self.HIDDEN_Y)
        try:
            self._label.lift()
        except Exception:
            pass
        self._slide_up()
        self._job = self._host.after(ms, self._hide)

    # ------------------------------------------------------------------ motion
    def _place(self, y: int) -> None:
        try:
            self._label.place(relx=0.5, rely=1.0, y=int(round(y)), anchor="s")
        except Exception:
            pass

    def _slide_up(self) -> None:
        if self._slide is not None:
            self._slide.cancel()
        start_y = self.HIDDEN_Y
        end_y = self.REST_Y
        base = COLORS["surface_hover"]
        text = COLORS["text"]

        def frame(t: float) -> None:
            self._place(lerp(start_y, end_y, t))
            self._label.configure(text_color=mix(base, text, t))

        self._slide = Tween(self._host, 180, frame, ease=ease_out_cubic)

    def _hide(self) -> None:
        self._job = None
        if self._slide is not None:
            self._slide.cancel()
        start_y = self.REST_Y
        end_y = self.HIDDEN_Y
        base = COLORS["surface_hover"]
        text = COLORS["text"]

        def frame(t: float) -> None:
            self._place(lerp(start_y, end_y, t))
            self._label.configure(text_color=mix(text, base, t))

        def done() -> None:
            try:
                self._label.place_forget()
            except Exception:
                pass

        self._slide = Tween(self._host, 140, frame, done, ease=ease_out_quad)
