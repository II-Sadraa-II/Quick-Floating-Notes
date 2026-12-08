"""Small reusable UI pieces: vector icon buttons, tooltips, search bar,
command palette, confirm buttons, and toast.

Icons are drawn with canvas primitives instead of emoji or an icon font, so
nothing depends on which glyphs a machine happens to have installed.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

from .anim import Tween, ease_out_cubic, ease_out_quad, lerp, mix
from .config import COLORS, FONT_FAMILY, FONT_MONO


def round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
               radius: float, **kwargs) -> int:
    """Draw a rounded rectangle on a canvas (Tk has no native one)."""
    points = [
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


# ------------------------------------------------------------ vector drawers
def _scale(val: float, size: int) -> float:
    return val * (size / 26.0)


def _draw_close(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(9), s(9), s(17), s(17), fill=color, width=1.7, capstyle="round")
    canvas.create_line(s(17), s(9), s(9), s(17), fill=color, width=1.7, capstyle="round")


def _draw_minimize(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(9), s(13.5), s(17), s(13.5), fill=color, width=1.7, capstyle="round")


def _draw_expand(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """Chevron up: restore the window from its collapsed bar."""
    s = lambda v: _scale(v, size)
    canvas.create_line(s(9), s(14.5), s(13), s(10), s(17), s(14.5), fill=color, width=1.7,
                       capstyle="round", joinstyle="round")


def _draw_size(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """A 2x2 grid of dots: the size preset picker."""
    s = lambda v: _scale(v, size)
    for x, y in ((7.5, 7.5), (14.0, 7.5), (7.5, 14.0), (14.0, 14.0)):
        round_rect(canvas, s(x), s(y), s(x + 4.8), s(y + 4.8), s(1.6), fill=color, outline="")


def _draw_pin(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_oval(
        s(9), s(5.5), s(17), s(13.5), outline=color, width=1.6,
        fill=color if active else "",
    )
    canvas.create_line(s(13), s(13.5), s(13), s(19), fill=color, width=1.7, capstyle="round")


def _draw_copy(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_rectangle(s(11), s(6.5), s(19), s(14.5), outline=color, width=1.5)
    canvas.create_rectangle(s(7), s(10.5), s(15), s(18.5), outline=color, width=1.5)


def _draw_plus(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(13), s(8.5), s(13), s(17.5), fill=color, width=1.7, capstyle="round")
    canvas.create_line(s(8.5), s(13), s(17.5), s(13), fill=color, width=1.7, capstyle="round")


def _draw_trash(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(7.5), s(9.5), s(18.5), s(9.5), fill=color, width=1.5, capstyle="round")
    canvas.create_line(s(11), s(6.5), s(15), s(6.5), fill=color, width=1.5, capstyle="round")
    canvas.create_line(s(9.5), s(9.5), s(10.3), s(18.5), fill=color, width=1.5, capstyle="round")
    canvas.create_line(s(16.5), s(9.5), s(15.7), s(18.5), fill=color, width=1.5, capstyle="round")
    canvas.create_line(s(10.3), s(18.5), s(15.7), s(18.5), fill=color, width=1.5, capstyle="round")


def _draw_check(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(8.5), s(13), s(11.8), s(16.3), s(17.5), s(9.3), fill=color, width=2,
                       capstyle="round", joinstyle="round")


def _draw_search(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_oval(s(7.5), s(7.5), s(15.5), s(15.5), outline=color, width=1.6)
    canvas.create_line(s(14.5), s(14.5), s(18.5), s(18.5), fill=color, width=1.7, capstyle="round")


def _draw_command(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """Sleek ``>_`` command-palette glyph."""
    s = lambda v: _scale(v, size)
    canvas.create_line(s(7.5), s(9.5), s(11.5), s(13.0), s(7.5), s(16.5),
                       fill=color, width=1.7, capstyle="round", joinstyle="round")
    canvas.create_line(s(13.0), s(16.5), s(18.5), s(16.5),
                       fill=color, width=1.7, capstyle="round")


def _draw_star(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    """Diamond/star priority marker (filled when active)."""
    s = lambda v: _scale(v, size)
    pts = [
        s(13), s(6.5),
        s(15.2), s(10.8),
        s(19.5), s(13),
        s(15.2), s(15.2),
        s(13), s(19.5),
        s(10.8), s(15.2),
        s(6.5), s(13),
        s(10.8), s(10.8),
    ]
    canvas.create_polygon(
        pts,
        outline=color,
        fill=color if active else "",
        width=1.4,
        joinstyle="round",
    )


def _draw_up(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(8.5), s(15), s(13), s(10.5), s(17.5), s(15), fill=color,
                       width=1.7, capstyle="round", joinstyle="round")


def _draw_down(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_line(s(8.5), s(11), s(13), s(15.5), s(17.5), s(11), fill=color,
                       width=1.7, capstyle="round", joinstyle="round")


def _draw_theme(canvas: tk.Canvas, color: str, active: bool, size: int) -> None:
    s = lambda v: _scale(v, size)
    canvas.create_oval(s(7), s(7), s(19), s(19), outline=color, width=1.6)
    canvas.create_oval(s(10.5), s(10.5), s(15.5), s(15.5), fill=color, outline="")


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
    "search": _draw_search,
    "command": _draw_command,
    "star": _draw_star,
    "up": _draw_up,
    "down": _draw_down,
    "theme": _draw_theme,
}


# ------------------------------------------------------------------ tooltips
class _TooltipManager:
    """Single shared floating dark tooltip pill for the whole app."""

    def __init__(self) -> None:
        self._win: Optional[tk.Toplevel] = None
        self._label: Optional[tk.Label] = None
        self._job: Optional[str] = None
        self._owner: Optional[tk.Misc] = None

    def schedule(self, widget: tk.Misc, text: str, delay_ms: int = 480) -> None:
        self.cancel()
        self._owner = widget
        try:
            self._job = widget.after(delay_ms, lambda: self._show(widget, text))
        except tk.TclError:
            self._job = None

    def cancel(self) -> None:
        if self._job is not None and self._owner is not None:
            try:
                self._owner.after_cancel(self._job)
            except Exception:
                pass
        self._job = None
        self._hide()

    def _show(self, widget: tk.Misc, text: str) -> None:
        self._job = None
        try:
            if not widget.winfo_exists() or not widget.winfo_ismapped():
                return
            x = widget.winfo_rootx() + widget.winfo_width() // 2
            y = widget.winfo_rooty() + widget.winfo_height() + 6
        except tk.TclError:
            return

        if self._win is None or not self._win.winfo_exists():
            win = tk.Toplevel(widget)
            win.overrideredirect(True)
            try:
                win.attributes("-topmost", True)
                win.attributes("-alpha", 0.96)
            except tk.TclError:
                pass
            frame = tk.Frame(win, bg=COLORS["border"], bd=1)
            frame.pack()
            lbl = tk.Label(
                frame,
                text=text,
                bg=COLORS["surface"],
                fg=COLORS["text"],
                font=(FONT_FAMILY, 9),
                padx=7,
                pady=3,
            )
            lbl.pack()
            self._win = win
            self._label = lbl
            self._frame = frame
        else:
            self._frame.configure(bg=COLORS["border"])
            self._label.configure(text=text, bg=COLORS["surface"], fg=COLORS["text"])

        self._win.update_idletasks()
        w = self._win.winfo_reqwidth()
        sw = widget.winfo_screenwidth()
        px = max(4, min(sw - w - 4, x - w // 2))
        self._win.geometry(f"+{px}+{y}")
        self._win.deiconify()
        self._win.lift()

    def _hide(self) -> None:
        if self._win is not None:
            try:
                if self._win.winfo_exists():
                    self._win.withdraw()
            except tk.TclError:
                pass


_TOOLTIPS = _TooltipManager()


def attach_tooltip(widget: tk.Misc, text: str, delay_ms: int = 480) -> None:
    """Attach a crisp dark tooltip pill to ``widget``."""
    widget.bind("<Enter>", lambda _e: _TOOLTIPS.schedule(widget, text, delay_ms), add="+")
    widget.bind("<Leave>", lambda _e: _TOOLTIPS.cancel(), add="+")
    widget.bind("<ButtonPress-1>", lambda _e: _TOOLTIPS.cancel(), add="+")
    widget.bind("<Destroy>", lambda _e: _TOOLTIPS.cancel(), add="+")


# --------------------------------------------------------------- IconButton
class IconButton(tk.Canvas):
    """A frameless icon button with hover and active (toggled) states."""

    HOVER_MS = 110

    def __init__(
        self,
        master: tk.Misc,
        icon: str,
        command: Callable[[], None],
        *,
        size: int = 26,
        bg: Optional[str] = None,
        fg: Optional[str] = None,
        hover_bg: Optional[str] = None,
        hover_fg: Optional[str] = None,
        active_fg: Optional[str] = None,
        active: bool = False,
        tooltip: Optional[str] = None,
        **kwargs,
    ) -> None:
        self._bg = bg or COLORS["bg"]
        self._fg = fg or COLORS["text_muted"]
        self._hover_bg = hover_bg or COLORS["surface"]
        self._hover_fg = hover_fg or COLORS["text"]
        self._active_fg = active_fg or COLORS["accent"]
        self._uses_custom_fg = fg is not None
        self._uses_custom_active_fg = active_fg is not None

        super().__init__(master, width=size, height=size, bg=self._bg,
                         highlightthickness=0, bd=0, cursor="hand2", **kwargs)
        self._icon = icon if icon in _DRAWERS else "check"
        self._command = command
        self._size = size
        self._active = bool(active)
        self._ease = 0.0
        self._tween: Optional[Tween] = None

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        if tooltip:
            attach_tooltip(self, tooltip)
        self._paint()

    def refresh_theme(
        self,
        bg: Optional[str] = None,
        fg: Optional[str] = None,
        active_fg: Optional[str] = None,
    ) -> None:
        self._bg = bg or COLORS["bg"]
        if fg is not None:
            self._fg = fg
        elif not self._uses_custom_fg:
            self._fg = COLORS["text_muted"]
        self._hover_bg = COLORS["surface"]
        self._hover_fg = COLORS["text"]
        if active_fg is not None:
            self._active_fg = active_fg
        elif not self._uses_custom_active_fg:
            self._active_fg = COLORS["accent"]
        try:
            self.configure(bg=self._bg)
        except tk.TclError:
            return
        self._paint()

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

        color = self._active_fg if self._active else mix(self._fg, self._hover_fg, ease)
        _DRAWERS[self._icon](self, color, self._active, self._size)

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active != self._active:
            self._active = active
            self._paint()

    def set_icon(self, icon: str) -> None:
        icon = icon if icon in _DRAWERS else self._icon
        if icon != self._icon:
            self._icon = icon
            self._paint()

    @property
    def is_active(self) -> bool:
        return self._active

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

    def _on_enter(self, _event=None) -> None:
        self._animate_ease(1.0)

    def _on_leave(self, _event=None) -> None:
        self._animate_ease(0.0)

    def _on_press(self, _event=None) -> None:
        return

    def _on_release(self, event=None) -> None:
        if event is not None and not (0 <= event.x <= self._size and 0 <= event.y <= self._size):
            return
        try:
            self._command()
        except Exception as exc:
            print(f"IconButton callback failed: {exc}")


# -------------------------------------------------------------- ConfirmButton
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

    def refresh_theme(self) -> None:
        if self._armed:
            self.configure(
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                text_color=COLORS["text"],
            )
        else:
            self.configure(
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
            )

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


# --------------------------------------------------------------------- Toast
class Toast:
    """A short-lived status pill at the bottom of the window ("Copied!")."""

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

    def refresh_theme(self) -> None:
        self._label.configure(
            fg_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
        )

    def show(self, text: str, ms: int = 1800) -> None:
        self._label.configure(text=f"  {text}  ", fg_color=COLORS["surface_hover"])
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

    def _place(self, y: float) -> None:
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


# ----------------------------------------------------------------- SearchBar
class SearchBar(ctk.CTkFrame):
    """Compact inline find bar triggered by ``Ctrl+F``."""

    def __init__(
        self,
        master: tk.Misc,
        on_query: Callable[[str, int], None],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=COLORS["surface"], corner_radius=8, height=30)
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self._on_query = on_query
        self._on_close = on_close
        self._index = 0
        self._total = 0

        self.entry = ctk.CTkEntry(
            self,
            placeholder_text="Find…",
            height=24,
            border_width=0,
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry.grid(row=0, column=0, sticky="ew", padx=(6, 4), pady=3)
        self.entry.bind("<KeyRelease>", self._on_type)
        self.entry.bind("<Return>", lambda _e: self.step(1))
        self.entry.bind("<Shift-Return>", lambda _e: self.step(-1))
        self.entry.bind("<Escape>", lambda _e: self.close())

        self._count_lbl = ctk.CTkLabel(
            self, text="", width=42, anchor="e",
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_MONO, size=10),
        )
        self._count_lbl.grid(row=0, column=1, padx=(0, 2))

        self._prev_btn = IconButton(
            self, "up", lambda: self.step(-1), size=22,
            bg=COLORS["surface"], tooltip="Previous (Shift+Enter)",
        )
        self._prev_btn.grid(row=0, column=2, padx=1)

        self._next_btn = IconButton(
            self, "down", lambda: self.step(1), size=22,
            bg=COLORS["surface"], tooltip="Next (Enter)",
        )
        self._next_btn.grid(row=0, column=3, padx=1)

        self._close_btn = IconButton(
            self, "close", self.close, size=22,
            bg=COLORS["surface"], tooltip="Close (Esc)",
        )
        self._close_btn.grid(row=0, column=4, padx=(1, 4))

    def refresh_theme(self) -> None:
        self.configure(fg_color=COLORS["surface"])
        self.entry.configure(
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
        )
        self._count_lbl.configure(text_color=COLORS["text_faint"])
        for btn in (self._prev_btn, self._next_btn, self._close_btn):
            btn.refresh_theme(bg=COLORS["surface"])

    def query(self) -> str:
        return self.entry.get()

    def open(self) -> None:
        self.entry.focus_set()
        self.entry.select_range(0, "end")
        self._on_query(self.query(), self._index)

    def close(self) -> None:
        self._on_close()

    def set_match_count(self, total: int, current_idx: int = 0) -> None:
        self._total = total
        if not self.query():
            self._count_lbl.configure(text="", text_color=COLORS["text_faint"])
        elif total == 0:
            self._count_lbl.configure(text="0/0", text_color=COLORS["danger"])
        else:
            shown = (current_idx % total) + 1
            self._count_lbl.configure(text=f"{shown}/{total}", text_color=COLORS["text_muted"])

    def step(self, delta: int) -> None:
        if self._total > 0:
            self._index = (self._index + delta) % self._total
        else:
            self._index = 0
        self._on_query(self.query(), self._index)

    def _on_type(self, _event=None) -> None:
        self._index = 0
        self._on_query(self.query(), self._index)


# ------------------------------------------------------------ CommandPalette
CommandItem = Tuple[str, str, str, Callable[[], None]]
# (category_badge, label, shortcut_hint, callback)


class CommandPalette(ctk.CTkFrame):
    """Raycast-style quick action overlay triggered by ``Ctrl+K``."""

    MAX_VISIBLE = 7

    def __init__(
        self,
        master: tk.Misc,
        items_provider: Callable[[], List[CommandItem]],
        on_dismiss: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface"],
            border_color=COLORS["accent"],
            border_width=1,
            corner_radius=11,
        )
        self._provider = items_provider
        self._on_dismiss = on_dismiss
        self._all_items: List[CommandItem] = []
        self._filtered: List[CommandItem] = []
        self._selected = 0
        self._rows: List[Tuple[ctk.CTkFrame, ctk.CTkLabel, ctk.CTkLabel, ctk.CTkLabel]] = []
        self._visible = False

        self.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            self,
            placeholder_text="Type a command, note, or theme…",
            height=34,
            corner_radius=8,
            border_width=0,
            fg_color=COLORS["bg"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))
        self.entry.bind("<KeyRelease>", self._on_filter_key)
        self.entry.bind("<Up>", lambda _e: self._move(-1))
        self.entry.bind("<Down>", lambda _e: self._move(1))
        self.entry.bind("<Return>", lambda _e: self._activate_selected())
        self.entry.bind("<Escape>", lambda _e: self.hide())

        self._list_frame = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self._list_frame.grid(row=1, column=0, sticky="ew", padx=6, pady=(0, 8))
        self._list_frame.grid_columnconfigure(0, weight=1)

    @property
    def is_open(self) -> bool:
        return self._visible

    def refresh_theme(self) -> None:
        self.configure(fg_color=COLORS["surface"], border_color=COLORS["accent"])
        self.entry.configure(
            fg_color=COLORS["bg"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
        )
        if self._visible:
            self._render_rows()

    def show(self) -> None:
        self._all_items = self._provider()
        self._visible = True
        self.entry.delete(0, "end")
        self._selected = 0
        self._apply_filter("")
        self.place(relx=0.5, y=54, anchor="n", relwidth=0.92)
        self.lift()
        self.entry.focus_set()

    def hide(self) -> None:
        if not self._visible:
            return
        self._visible = False
        self.place_forget()
        self._on_dismiss()

    def _on_filter_key(self, event: tk.Event) -> None:
        if event.keysym in ("Up", "Down", "Return", "Escape"):
            return
        self._selected = 0
        self._apply_filter(self.entry.get())

    def _apply_filter(self, query: str) -> None:
        q = query.strip().lower()
        if not q:
            self._filtered = list(self._all_items)
        else:
            terms = q.split()
            self._filtered = [
                item for item in self._all_items
                if all(t in f"{item[0]} {item[1]} {item[2]}".lower() for t in terms)
            ]
        self._render_rows()

    def _render_rows(self) -> None:
        for child in self._list_frame.winfo_children():
            child.destroy()
        self._rows.clear()

        visible_items = self._filtered[:self.MAX_VISIBLE]
        if not visible_items:
            empty = ctk.CTkLabel(
                self._list_frame,
                text="No matching commands",
                text_color=COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                anchor="w",
            )
            empty.grid(row=0, column=0, sticky="ew", padx=8, pady=6)
            return

        self._selected = max(0, min(self._selected, len(visible_items) - 1))
        for idx, (badge, label, shortcut, _cb) in enumerate(visible_items):
            is_sel = idx == self._selected
            row = ctk.CTkFrame(
                self._list_frame,
                fg_color=COLORS["accent_soft"] if is_sel else COLORS["surface"],
                corner_radius=7,
                height=28,
                cursor="hand2",
            )
            row.grid(row=idx, column=0, sticky="ew", pady=1)
            row.grid_propagate(False)
            row.grid_columnconfigure(1, weight=1)

            badge_lbl = ctk.CTkLabel(
                row,
                text=badge,
                fg_color=COLORS["bg"],
                corner_radius=5,
                text_color=COLORS["accent"] if is_sel else COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_MONO, size=9, weight="bold"),
                width=42,
                height=18,
            )
            badge_lbl.grid(row=0, column=0, padx=(6, 6), pady=4)

            title_lbl = ctk.CTkLabel(
                row,
                text=label,
                anchor="w",
                text_color=COLORS["text"] if is_sel else COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            title_lbl.grid(row=0, column=1, sticky="ew")

            hint_lbl = ctk.CTkLabel(
                row,
                text=shortcut,
                anchor="e",
                text_color=COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_MONO, size=10),
            )
            hint_lbl.grid(row=0, column=2, padx=(6, 8))

            for w in (row, badge_lbl, title_lbl, hint_lbl):
                w.bind("<Button-1>", lambda _e, i=idx: self._click_row(i))
                w.bind("<Enter>", lambda _e, i=idx: self._hover_row(i))

            self._rows.append((row, badge_lbl, title_lbl, hint_lbl))

    def _update_selection_highlight(self) -> None:
        for idx, (row, badge_lbl, title_lbl, _hint) in enumerate(self._rows):
            is_sel = idx == self._selected
            row.configure(fg_color=COLORS["accent_soft"] if is_sel else COLORS["surface"])
            badge_lbl.configure(
                fg_color=COLORS["bg"],
                text_color=COLORS["accent"] if is_sel else COLORS["text_faint"],
            )
            title_lbl.configure(text_color=COLORS["text"] if is_sel else COLORS["text_muted"])

    def _move(self, delta: int) -> str:
        count = min(len(self._filtered), self.MAX_VISIBLE)
        if count > 0:
            self._selected = (self._selected + delta) % count
            self._update_selection_highlight()
        return "break"

    def _hover_row(self, idx: int) -> None:
        if idx != self._selected:
            self._selected = idx
            self._update_selection_highlight()

    def _click_row(self, idx: int) -> None:
        self._selected = idx
        self._activate_selected()

    def _activate_selected(self) -> str:
        visible = self._filtered[:self.MAX_VISIBLE]
        if not visible:
            self.hide()
            return "break"
        item = visible[self._selected]
        self.hide()
        try:
            item[3]()
        except Exception as exc:
            print(f"Command failed: {exc}")
        return "break"
