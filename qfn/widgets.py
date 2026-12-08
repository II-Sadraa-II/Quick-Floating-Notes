"""Reusable high-craft UI components: anti-aliased IconButton, SegmentedTabs,
tooltips, ThemeStudio popover, SearchBar, CommandPalette, ConfirmButton, Toast.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

from PIL import Image, ImageDraw, ImageTk

from .anim import Tween, clamp, ease_out_cubic, ease_out_quad, ease_out_quart, lerp, mix
from .config import (
    COLORS,
    FONT_FAMILY,
    FONT_MONO,
    MAX_OPACITY,
    MIN_OPACITY,
    theme_keys,
    theme_label,
    theme_preview,
)
from .icons import SUPPORTED_ICONS, render_icon_tk


def _widget_scale(widget: tk.Misc) -> float:
    try:
        return float(ctk.ScalingTracker.get_widget_scaling(widget))
    except Exception:
        return 1.0


# ------------------------------------------------------------------ tooltips
class _TooltipManager:
    """Single shared floating tooltip pill for the whole app."""

    def __init__(self) -> None:
        self._win: Optional[tk.Toplevel] = None
        self._label: Optional[tk.Label] = None
        self._frame: Optional[tk.Frame] = None
        self._job: Optional[str] = None
        self._owner: Optional[tk.Misc] = None

    def schedule(self, widget: tk.Misc, text: str, delay_ms: int = 440) -> None:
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
                padx=8,
                pady=3,
            )
            lbl.pack()
            self._win = win
            self._label = lbl
            self._frame = frame
        else:
            if self._frame is not None:
                self._frame.configure(bg=COLORS["border"])
            if self._label is not None:
                self._label.configure(
                    text=text,
                    bg=COLORS["surface"],
                    fg=COLORS["text"],
                    font=(FONT_FAMILY, 9),
                )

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


def attach_tooltip(widget: tk.Misc, text: str, delay_ms: int = 440) -> None:
    """Attach a crisp tooltip pill to ``widget``."""
    widget.bind("<Enter>", lambda _e: _TOOLTIPS.schedule(widget, text, delay_ms), add="+")
    widget.bind("<Leave>", lambda _e: _TOOLTIPS.cancel(), add="+")
    widget.bind("<ButtonPress-1>", lambda _e: _TOOLTIPS.cancel(), add="+")
    widget.bind("<Destroy>", lambda _e: _TOOLTIPS.cancel(), add="+")


# --------------------------------------------------------------- IconButton
class IconButton(tk.Label):
    """Anti-aliased 4x-SSAA icon button with smooth animated hover/active states."""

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

        px_size = max(16, round(size * _widget_scale(master)))
        super().__init__(
            master,
            width=px_size,
            height=px_size,
            bg=self._bg,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            **kwargs,
        )
        self._icon = icon if icon in SUPPORTED_ICONS else "check"
        self._command = command
        self._size = px_size
        self._active = bool(active)
        self._ease = 0.0
        self._tween: Optional[Tween] = None
        self._photo_ref = None

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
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
        ease = self._ease
        if self._active:
            pill = mix(self._bg, COLORS["accent_soft"], min(1.0, 0.50 + 0.50 * ease))
            fg = self._active_fg
        elif ease > 0.02:
            pill = mix(self._bg, self._hover_bg, ease)
            fg = mix(self._fg, self._hover_fg, ease)
        else:
            pill = None
            fg = self._fg

        photo = render_icon_tk(
            self._icon,
            self._size,
            fg,
            self._bg,
            pill_hex=pill,
            active=self._active,
            radius=max(5, round(7 * (self._size / 26.0))),
        )
        self._photo_ref = photo
        try:
            self.configure(image=photo)
        except tk.TclError:
            pass

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active != self._active:
            self._active = active
            self._paint()

    def set_icon(self, icon: str) -> None:
        icon = icon if icon in SUPPORTED_ICONS else self._icon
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

    def _on_release(self, event=None) -> None:
        if event is not None and not (0 <= event.x <= self._size and 0 <= event.y <= self._size):
            return
        try:
            self._command()
        except Exception as exc:
            print(f"IconButton callback failed: {exc}")


# ------------------------------------------------------------- SegmentedTabs
class SegmentedTabs(tk.Canvas):
    """Anti-aliased 4x-SSAA segmented tab control with a silky sliding pill."""

    SSAA = 4

    def __init__(
        self,
        master: tk.Misc,
        items: Tuple[Tuple[str, str], ...],
        on_select: Callable[[str], None],
        *,
        width: int = 114,
        height: int = 30,
    ) -> None:
        scale = _widget_scale(master)
        self._cw = max(80, round(width * scale))
        self._ch = max(24, round(height * scale))
        super().__init__(
            master,
            width=self._cw,
            height=self._ch,
            bg=COLORS["bg"],
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self._items = items
        self._on_select = on_select
        self._active_idx = 0
        self._pos = 0.0
        self._tween: Optional[Tween] = None
        self._hover_idx: Optional[int] = None
        self._bg_photo: Optional[ImageTk.PhotoImage] = None

        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self._paint()

    def set_active(self, key: str, animate: bool = True) -> None:
        idx = next((i for i, (k, _lbl) in enumerate(self._items) if k == key), 0)
        self._active_idx = idx
        target = float(idx)
        if not animate or abs(target - self._pos) < 0.01:
            if self._tween is not None:
                self._tween.cancel()
                self._tween = None
            self._pos = target
            self._paint()
            return
        start = self._pos
        if self._tween is not None:
            self._tween.cancel()

        def frame(t: float) -> None:
            self._pos = clamp(lerp(start, target, t), 0.0, float(len(self._items) - 1))
            self._paint()

        def done() -> None:
            self._tween = None
            self._pos = target
            self._paint()

        self._tween = Tween(self, 200, frame, done, ease=ease_out_quart)

    def refresh_theme(self) -> None:
        try:
            self.configure(bg=COLORS["bg"])
        except tk.TclError:
            return
        self._paint()

    @staticmethod
    def _rgba(hex_c: str) -> Tuple[int, int, int, int]:
        h = str(hex_c).strip().lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)

    def _paint(self) -> None:
        n = max(1, len(self._items))
        s = self.SSAA
        hi_w, hi_h = self._cw * s, self._ch * s
        img = Image.new("RGBA", (hi_w, hi_h), self._rgba(COLORS["bg"]))
        draw = ImageDraw.Draw(img)

        # Outer capsule
        draw.rounded_rectangle((0, 0, hi_w - 1, hi_h - 1), radius=9 * s, fill=self._rgba(COLORS["surface"]))

        pad = 3 * s
        seg_w = (hi_w - pad * 2) / n

        # Subtle hover highlight on inactive segment
        if self._hover_idx is not None and self._hover_idx != self._active_idx:
            hx1 = pad + self._hover_idx * seg_w
            hover_col = mix(COLORS["surface"], COLORS["surface_hover"], 0.45)
            draw.rounded_rectangle(
                (hx1, pad, hx1 + seg_w, hi_h - pad),
                radius=7 * s,
                fill=self._rgba(hover_col),
            )

        # Sliding pill
        px1 = pad + self._pos * seg_w
        px2 = px1 + seg_w
        pill_base = COLORS.get("surface_card", COLORS["surface_hover"])
        pill_col = mix(pill_base, COLORS["accent_soft"], 0.35)
        draw.rounded_rectangle(
            (px1, pad, px2, hi_h - pad),
            radius=7 * s,
            fill=self._rgba(pill_col),
        )

        down = img.resize((self._cw, self._ch), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(down)
        self._bg_photo = photo

        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=photo)

        c_seg = (self._cw - 6) / n
        for i, (_key, label) in enumerate(self._items):
            cx = 3 + (i + 0.5) * c_seg
            cy = self._ch / 2.0
            closeness = max(0.0, 1.0 - abs(self._pos - i))
            txt_col = mix(COLORS["text_faint"], COLORS["text"], closeness)
            self.create_text(cx, cy, text=label, fill=txt_col, font=(FONT_FAMILY, 10, "bold"))

    def _index_at(self, x: int) -> int:
        n = len(self._items)
        idx = int((x / max(1, self._cw)) * n)
        return max(0, min(n - 1, idx))

    def _on_motion(self, event: tk.Event) -> None:
        idx = self._index_at(event.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._paint()

    def _on_leave(self, _event=None) -> None:
        if self._hover_idx is not None:
            self._hover_idx = None
            self._paint()

    def _on_click(self, event: tk.Event) -> None:
        if not (0 <= event.x <= self._cw and 0 <= event.y <= self._ch):
            return
        idx = self._index_at(event.x)
        key = self._items[idx][0]
        self._on_select(key)


# -------------------------------------------------------------- ConfirmButton
class ConfirmButton(ctk.CTkButton):
    """A small pill button that needs two clicks, so nothing is wiped by accident."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        command: Callable[[], None],
        *,
        confirm_text: str = "Sure?",
        confirm_ms: int = 2600,
        width: int = 56,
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
                bg_color=COLORS["bg"],
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                text_color="#FFFFFF",
            )
        else:
            self.configure(
                bg_color=COLORS["bg"],
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
            )

    def _on_click(self) -> None:
        if not self._armed:
            self._armed = True
            self.configure(text=self._confirm_text, fg_color=COLORS["danger"],
                           hover_color=COLORS["danger_hover"], text_color="#FFFFFF")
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
        self.configure(text=self._idle_text, bg_color=COLORS["bg"], fg_color=COLORS["surface"],
                       hover_color=COLORS["surface_hover"], text_color=COLORS["text_muted"])


# --------------------------------------------------------------------- Toast
class Toast:
    """A short-lived status pill at the bottom of the window ("Copied!")."""

    REST_Y = -18
    HIDDEN_Y = 8

    def __init__(self, host: tk.Misc) -> None:
        self._host = host
        self._job: Optional[str] = None
        self._slide: Optional[Tween] = None
        self._label = ctk.CTkLabel(
            host,
            text="",
            fg_color=COLORS["surface_hover"],
            corner_radius=11,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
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
        self._label.configure(text_color=COLORS["text"])

        def frame(t: float) -> None:
            self._place(lerp(start_y, end_y, t))

        self._slide = Tween(self._host, 200, frame, ease=ease_out_quart)

    def _hide(self) -> None:
        self._job = None
        if self._slide is not None:
            self._slide.cancel()
        start_y = self.REST_Y
        end_y = self.HIDDEN_Y

        def frame(t: float) -> None:
            self._place(lerp(start_y, end_y, t))

        def done() -> None:
            try:
                self._label.place_forget()
            except Exception:
                pass

        self._slide = Tween(self._host, 150, frame, done, ease=ease_out_quad)


# --------------------------------------------------------------- ThemeStudio
class ThemeStudio(ctk.CTkFrame):
    """Animated in-window studio for live visual theme switching, opacity, and toggles."""

    REST_Y = 52
    START_Y = 38

    def __init__(
        self,
        master: tk.Misc,
        *,
        on_select_theme: Callable[[str], None],
        on_opacity_change: Callable[[float], None],
        on_step_font: Callable[[int], None],
        on_toggle_mono: Callable[[], None],
        on_toggle_md: Callable[[], None],
        on_toggle_ghost: Callable[[], None],
        on_toggle_shade: Callable[[], None],
        state_provider: Callable[[], Dict[str, object]],
        on_dismiss: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface_card"],
            border_color=COLORS["accent"],
            border_width=1,
            corner_radius=12,
        )
        self._on_select_theme = on_select_theme
        self._on_opacity_change = on_opacity_change
        self._on_step_font = on_step_font
        self._on_toggle_mono = on_toggle_mono
        self._on_toggle_md = on_toggle_md
        self._on_toggle_ghost = on_toggle_ghost
        self._on_toggle_shade = on_toggle_shade
        self._state_provider = state_provider
        self._on_dismiss = on_dismiss
        self._visible = False
        self._slide_tween: Optional[Tween] = None
        self._cards: Dict[str, Tuple[ctk.CTkFrame, ctk.CTkFrame, ctk.CTkLabel]] = {}

        self.grid_columnconfigure(0, weight=1)

        # Header
        top = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        top.grid_columnconfigure(0, weight=1)

        self._title_lbl = ctk.CTkLabel(
            top,
            text="Appearance & Themes",
            anchor="w",
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        self._title_lbl.grid(row=0, column=0, sticky="w")

        self._close_btn = IconButton(
            top, "close", self.hide, size=22, bg=COLORS["surface_card"], tooltip="Close (Esc)"
        )
        self._close_btn.grid(row=0, column=1, sticky="e")

        # Theme swatch grid (2 columns) — built once and updated in place
        self._grid = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self._grid.grid(row=1, column=0, sticky="ew", padx=9, pady=(0, 8))
        self._grid.grid_columnconfigure((0, 1), weight=1, uniform="tcol")
        self._build_theme_cards()

        # Opacity control
        self._op_row = ctk.CTkFrame(self, fg_color=COLORS["surface"], corner_radius=8)
        self._op_row.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 8))
        self._op_row.grid_columnconfigure(1, weight=1)

        self._op_title = ctk.CTkLabel(
            self._op_row, text="Opacity", text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        self._op_title.grid(row=0, column=0, padx=(10, 6), pady=6)

        self._op_slider = ctk.CTkSlider(
            self._op_row,
            from_=MIN_OPACITY,
            to=MAX_OPACITY,
            height=14,
            border_width=3,
            fg_color=COLORS["bg"],
            progress_color=COLORS["accent"],
            button_color=COLORS["text"],
            button_hover_color=COLORS["accent"],
            command=self._handle_opacity,
        )
        self._op_slider.grid(row=0, column=1, sticky="ew", pady=6)

        self._op_pct = ctk.CTkLabel(
            self._op_row, text="95%", width=36, anchor="e",
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_MONO, size=10, weight="bold"),
        )
        self._op_pct.grid(row=0, column=2, padx=(6, 10), pady=6)

        # Responsive 2-row quick controls (never clips even on Compact 310px!)
        self._toggles_row = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self._toggles_row.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 10))
        self._toggles_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="qbtn")
        self._toggle_btns: Dict[str, ctk.CTkButton] = {}
        self._build_toggles()

    def _build_toggles(self) -> None:
        font_bar = ctk.CTkFrame(self._toggles_row, fg_color="transparent", corner_radius=0)
        font_bar.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
        font_bar.grid_columnconfigure(1, weight=1)

        self._font_title = ctk.CTkLabel(
            font_bar, text="Text Size", text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        self._font_title.grid(row=0, column=0, sticky="w", padx=(2, 0))

        zoom_wrap = ctk.CTkFrame(font_bar, fg_color="transparent", corner_radius=0)
        zoom_wrap.grid(row=0, column=2, sticky="e")

        self._font_minus = ctk.CTkButton(
            zoom_wrap, text="A-", width=30, height=24, corner_radius=6,
            fg_color=COLORS["surface"], hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=lambda: self._step_font(-1),
        )
        self._font_minus.pack(side="left", padx=(0, 3))

        self._font_lbl = ctk.CTkLabel(
            zoom_wrap, text="13px", width=34,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_MONO, size=10, weight="bold"),
        )
        self._font_lbl.pack(side="left")

        self._font_plus = ctk.CTkButton(
            zoom_wrap, text="A+", width=30, height=24, corner_radius=6,
            fg_color=COLORS["surface"], hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=lambda: self._step_font(1),
        )
        self._font_plus.pack(side="left", padx=(3, 0))

        specs = (
            ("mono", "Mono", self._on_toggle_mono),
            ("md", "Markdown", self._on_toggle_md),
            ("ghost", "Ghost", self._on_toggle_ghost),
            ("shade", "Auto-Shade", self._on_toggle_shade),
        )
        for col, (key, label, cmd) in enumerate(specs):
            btn = ctk.CTkButton(
                self._toggles_row,
                text=label,
                height=25,
                corner_radius=7,
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=lambda k=key, c=cmd: self._trigger_toggle(k, c),
            )
            btn.grid(row=1, column=col, sticky="ew", padx=2)
            self._toggle_btns[key] = btn

    @property
    def is_open(self) -> bool:
        return self._visible

    def _build_theme_cards(self) -> None:
        for idx, tkey in enumerate(theme_keys()):
            bg_c, card_c, acc_c = theme_preview(tkey)
            card = ctk.CTkFrame(
                self._grid,
                fg_color=COLORS["surface"],
                border_color=COLORS["border"],
                border_width=1,
                corner_radius=9,
                height=34,
                cursor="hand2",
            )
            card.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=3, pady=3)
            card.grid_propagate(False)
            card.grid_columnconfigure(3, weight=1)

            sw_bg = ctk.CTkFrame(card, fg_color=bg_c, width=9, height=16, corner_radius=3,
                                 border_width=1, border_color=COLORS["border"])
            sw_bg.grid(row=0, column=0, padx=(7, 2), pady=9)
            sw_card = ctk.CTkFrame(card, fg_color=card_c, width=9, height=16, corner_radius=3)
            sw_card.grid(row=0, column=1, padx=(0, 2), pady=9)
            sw_acc = ctk.CTkFrame(card, fg_color=acc_c, width=9, height=16, corner_radius=3)
            sw_acc.grid(row=0, column=2, padx=(0, 6), pady=9)

            lbl = ctk.CTkLabel(
                card,
                text=theme_label(tkey),
                anchor="w",
                text_color=COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            )
            lbl.grid(row=0, column=3, sticky="ew", padx=(0, 5))

            for w in (card, sw_bg, sw_card, sw_acc, lbl):
                w.bind("<Button-1>", lambda _e, k=tkey: self._pick_theme(k))
            self._cards[tkey] = (card, sw_bg, lbl)

    def show(self) -> None:
        if self._slide_tween is not None:
            self._slide_tween.cancel()
        self._visible = True
        self.refresh()
        self.place(relx=0.5, y=self.START_Y, anchor="n", relwidth=0.92)
        self.lift()

        def frame(t: float) -> None:
            try:
                self.place_configure(y=round(lerp(self.START_Y, self.REST_Y, t)))
            except tk.TclError:
                pass

        self._slide_tween = Tween(self, 180, frame, ease=ease_out_quart)

    def hide(self) -> None:
        if not self._visible:
            return
        self._visible = False
        if self._slide_tween is not None:
            self._slide_tween.cancel()

        def frame(t: float) -> None:
            try:
                self.place_configure(y=round(lerp(self.REST_Y, self.START_Y, t)))
            except tk.TclError:
                pass

        def done() -> None:
            self._slide_tween = None
            try:
                self.place_forget()
            except tk.TclError:
                pass
            self._on_dismiss()

        self._slide_tween = Tween(self, 130, frame, done, ease=ease_out_quad)

    def _step_font(self, delta: int) -> None:
        self._on_step_font(delta)
        self.refresh()

    def _trigger_toggle(self, key: str, fn: Callable[[], None]) -> None:
        fn()
        if key == "ghost" and bool(self._state_provider().get("ghost_mode")):
            # Close the studio immediately so the user doesn't see a stuck card while click-through!
            self.hide()
            return
        self.refresh()

    def _handle_opacity(self, value: float) -> None:
        self._op_pct.configure(text=f"{round(float(value) * 100)}%")
        self._on_opacity_change(float(value))

    def refresh(self) -> None:
        st = self._state_provider()
        active_theme = str(st.get("theme", "violet"))
        opacity = float(st.get("opacity", 0.95))
        font_size = int(st.get("font_size", 13))

        self.configure(fg_color=COLORS["surface_card"], border_color=COLORS["accent"])
        self._title_lbl.configure(text_color=COLORS["text"])
        self._font_title.configure(text_color=COLORS["text_muted"])
        self._close_btn.refresh_theme(bg=COLORS["surface_card"])

        self._op_row.configure(fg_color=COLORS["surface"])
        self._op_title.configure(text_color=COLORS["text_muted"])
        self._op_pct.configure(text=f"{round(opacity * 100)}%", text_color=COLORS["text"])
        self._op_slider.configure(
            fg_color=COLORS["bg"],
            progress_color=COLORS["accent"],
            button_color=COLORS["text"],
            button_hover_color=COLORS["accent"],
        )
        self._op_slider.set(opacity)

        self._font_lbl.configure(text=f"{font_size}px", text_color=COLORS["text"])
        for fbtn in (self._font_minus, self._font_plus):
            fbtn.configure(
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
            )

        states = {
            "mono": bool(st.get("mono_mode", False)),
            "md": bool(st.get("markdown_hl", True)),
            "ghost": bool(st.get("ghost_mode", False)),
            "shade": bool(st.get("auto_shade", False)),
        }
        for k, btn in self._toggle_btns.items():
            on = states[k]
            btn.configure(
                fg_color=COLORS["accent_soft"] if on else COLORS["surface"],
                hover_color=COLORS["accent_hover"] if on else COLORS["surface_hover"],
                text_color=COLORS["accent"] if on else COLORS["text_muted"],
            )

        for tkey, (card, sw_bg, lbl) in self._cards.items():
            is_act = tkey == active_theme
            card.configure(
                fg_color=COLORS["surface"],
                border_color=COLORS["accent"] if is_act else COLORS["border"],
                border_width=2 if is_act else 1,
            )
            sw_bg.configure(border_color=COLORS["border"])
            lbl.configure(
                text_color=COLORS["text"] if is_act else COLORS["text_muted"],
                font=ctk.CTkFont(
                    family=FONT_FAMILY, size=11, weight="bold" if is_act else "normal"
                ),
            )

    def _pick_theme(self, key: str) -> None:
        self._on_select_theme(key)
        if self._visible:
            self.refresh()


# ----------------------------------------------------------------- SearchBar
class SearchBar(ctk.CTkFrame):
    """Compact inline find bar triggered by ``Ctrl+F``."""

    def __init__(
        self,
        master: tk.Misc,
        on_query: Callable[[str, int], None],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=COLORS["surface"], corner_radius=9, height=32)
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
        self.entry.grid(row=0, column=0, sticky="ew", padx=(8, 4), pady=4)
        self.entry.bind("<KeyRelease>", self._on_type)
        self.entry.bind("<Return>", lambda _e: self.step(1))
        self.entry.bind("<Shift-Return>", lambda _e: self.step(-1))
        self.entry.bind("<Escape>", lambda _e: self._esc())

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
        self._close_btn.grid(row=0, column=4, padx=(1, 5))

    def _esc(self) -> str:
        self.close()
        return "break"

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


class CommandPalette(ctk.CTkFrame):
    """Animated Raycast-style quick action overlay triggered by ``Ctrl+K``."""

    MAX_VISIBLE = 7
    REST_Y = 52
    START_Y = 38

    def __init__(
        self,
        master: tk.Misc,
        items_provider: Callable[[], List[CommandItem]],
        on_dismiss: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface_card"],
            border_color=COLORS["accent"],
            border_width=1,
            corner_radius=12,
        )
        self._provider = items_provider
        self._on_dismiss = on_dismiss
        self._all_items: List[CommandItem] = []
        self._filtered: List[CommandItem] = []
        self._selected = 0
        self._rows: List[Tuple[ctk.CTkFrame, ctk.CTkLabel, ctk.CTkLabel, ctk.CTkLabel]] = []
        self._visible = False
        self._slide_tween: Optional[Tween] = None

        self.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            self,
            placeholder_text="Type a command, note, or theme…",
            height=34,
            corner_radius=8,
            border_width=0,
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))
        self.entry.bind("<KeyRelease>", self._on_filter_key)
        self.entry.bind("<Up>", lambda _e: self._move(-1))
        self.entry.bind("<Down>", lambda _e: self._move(1))
        self.entry.bind("<Return>", lambda _e: self._activate_selected())
        self.entry.bind("<Escape>", lambda _e: self._esc())

        self._list_frame = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self._list_frame.grid(row=1, column=0, sticky="ew", padx=6, pady=(0, 8))
        self._list_frame.grid_columnconfigure(0, weight=1)

    def _esc(self) -> str:
        self.hide()
        return "break"

    @property
    def is_open(self) -> bool:
        return self._visible

    def refresh_theme(self) -> None:
        self.configure(fg_color=COLORS["surface_card"], border_color=COLORS["accent"])
        self.entry.configure(
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
        )
        if self._visible:
            self._render_rows()

    def show(self) -> None:
        if self._slide_tween is not None:
            self._slide_tween.cancel()
        self._all_items = self._provider()
        self._visible = True
        self.entry.delete(0, "end")
        self._selected = 0
        self._apply_filter("")
        self.place(relx=0.5, y=self.START_Y, anchor="n", relwidth=0.92)
        self.lift()
        self.entry.focus_set()

        def frame(t: float) -> None:
            try:
                self.place_configure(y=round(lerp(self.START_Y, self.REST_Y, t)))
            except tk.TclError:
                pass

        self._slide_tween = Tween(self, 180, frame, ease=ease_out_quart)

    def hide(self) -> None:
        if not self._visible:
            return
        self._visible = False
        if self._slide_tween is not None:
            self._slide_tween.cancel()

        def frame(t: float) -> None:
            try:
                self.place_configure(y=round(lerp(self.REST_Y, self.START_Y, t)))
            except tk.TclError:
                pass

        def done() -> None:
            self._slide_tween = None
            try:
                self.place_forget()
            except tk.TclError:
                pass
            self._on_dismiss()

        self._slide_tween = Tween(self, 120, frame, done, ease=ease_out_quad)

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
                fg_color=COLORS["accent_soft"] if is_sel else COLORS["surface_card"],
                corner_radius=7,
                height=29,
                cursor="hand2",
            )
            row.grid(row=idx, column=0, sticky="ew", pady=1)
            row.grid_propagate(False)
            row.grid_columnconfigure(1, weight=1)

            badge_lbl = ctk.CTkLabel(
                row,
                text=badge,
                fg_color=COLORS["surface"],
                corner_radius=5,
                text_color=COLORS["accent"] if is_sel else COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_MONO, size=9, weight="bold"),
                width=42,
                height=18,
            )
            badge_lbl.grid(row=0, column=0, padx=(6, 6), pady=5)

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
            row.configure(fg_color=COLORS["accent_soft"] if is_sel else COLORS["surface_card"])
            badge_lbl.configure(
                fg_color=COLORS["surface"],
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
