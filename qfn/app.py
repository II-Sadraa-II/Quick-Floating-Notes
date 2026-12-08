"""The main window: a frameless, always-on-top scratchpad for Windows.

Structure
---------
header   : tab switcher (Notes | Tasks), opacity, pin, size, minimize, close
hairline : 1 px divider
body     : the notes editor or the task checklist (swapped, never rebuilt)
footer   : auto-save status, word count, Copy, Clear

Motion
------
* one tween engine (:mod:`qfn.anim`) drives every change;
* the window fades and slides in, and fades out when it hides to the tray;
* size presets grow or shrink the window around its centre;
* the "minimize" button collapses it to its header bar and expands it back;
* a 1 px accent border glows on focus, Hyprland style.

Everything persistent goes through :class:`qfn.storage.Store`; this module only
builds widgets and forwards user intent.
"""

from __future__ import annotations

import queue
import time
import tkinter as tk
import traceback
from typing import Any, Callable, Optional

import customtkinter as ctk

from .anim import Tween, clamp, ease_out_cubic, ease_out_gentle, lerp, mix
from .config import (
    APP_NAME,
    COLLAPSED_HEIGHT,
    COLORS,
    DEFAULT_SIZE,
    FONT_FAMILY,
    HOTKEY,
    MAX_OPACITY,
    MIN_OPACITY,
    size_keys,
    size_presets,
)
from .platform_utils import apply_rounded_corners
from .storage import Store
from .tasklist import TaskList
from .tray import HotkeyManager, TrayController
from .widgets import ConfirmButton, IconButton, Toast

SIZES = size_presets()
SIZE_ORDER = size_keys()


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class QuickNotesApp(ctk.CTk):
    """The application window."""

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("dark")

        # ---------------------------------------------------------- state
        self.store = Store(on_saved=self._on_state_saved)
        self.store.load()
        settings = self.store.settings
        self.pinned = bool(settings.get("pinned", True))
        try:
            stored_opacity = float(settings.get("opacity", 0.95))
        except (TypeError, ValueError):
            stored_opacity = 0.95
        self._opacity = _clamp(stored_opacity, MIN_OPACITY, MAX_OPACITY)
        self._alpha = self._opacity
        stored_size = settings.get("size")
        self._size_key = stored_size if stored_size in SIZES else DEFAULT_SIZE
        self._tab = "tasks" if settings.get("tab") == "tasks" else "notes"
        self._collapsed = False

        self._queue: queue.Queue = queue.Queue()
        self._drag_offset: Optional[tuple] = None
        self._tray: Optional[TrayController] = None
        self._hotkey: Optional[HotkeyManager] = None
        self._pending_messages: list = list(self.store.problems)

        # Animation handles. Each one is cancelled before a new run of the same
        # kind starts, so fast clicking never stacks two tweens on one value.
        self._geom_tween: Optional[Tween] = None
        self._alpha_tween: Optional[Tween] = None
        self._glow_tween: Optional[Tween] = None
        self._pill_tween: Optional[Tween] = None
        self._glow_color = COLORS["border"]
        self._pill_x = 1.0

        # ------------------------------------------------------------ build
        self._build_window()
        self._build_ui()
        self._restore_geometry()
        self._apply_pin()
        self._apply_opacity()
        self._select_tab(self._tab, persist=False)
        self._pump_queue()

        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.after(30, self._start_services)
        self.after(250, lambda: apply_rounded_corners(self))
        self.after(800, self._show_pending_messages)
        self.after(30000, self._periodic_flush)
        self.after(60, self._intro)

    # ------------------------------------------------------------- window
    def _build_window(self) -> None:
        self.title(APP_NAME)
        self.configure(fg_color=COLORS["bg"])
        _label, width, height = SIZES[self._size_key]
        self.geometry(f"{width}x{height}")
        # Frameless: no OS title bar; the header becomes the drag handle.
        self.overrideredirect(True)
        try:
            self.attributes("-alpha", self._opacity)
        except tk.TclError:
            pass

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---- header ----------------------------------------------------
        self._header = ctk.CTkFrame(self, fg_color=COLORS["bg"], corner_radius=0, height=44)
        self._header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        self._header.grid_propagate(False)
        self._header.grid_columnconfigure(1, weight=1)  # empty middle strip = drag area

        tabs = ctk.CTkFrame(self._header, fg_color=COLORS["bg"], corner_radius=0, width=104, height=28)
        tabs.grid(row=0, column=0, sticky="w", pady=8)
        tabs.grid_propagate(False)

        # The pill slides under the active tab instead of switching colour abruptly.
        self._tab_pill = ctk.CTkFrame(tabs, fg_color=COLORS["surface"], corner_radius=8,
                                      width=50, height=26)
        self._tab_pill.place(x=1, y=1)

        self._tab_buttons = {}
        for index, (key, label) in enumerate((("notes", "Notes"), ("tasks", "Tasks"))):
            button = ctk.CTkButton(
                tabs,
                text=label,
                width=50,
                height=26,
                corner_radius=8,
                fg_color="transparent",
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                command=lambda k=key: self._select_tab(k),
            )
            button.place(x=1 + index * 52, y=1)
            self._tab_buttons[key] = button

        controls = ctk.CTkFrame(self._header, fg_color=COLORS["bg"], corner_radius=0)
        controls.grid(row=0, column=2, sticky="e", pady=8)

        self._opacity_slider = ctk.CTkSlider(
            controls,
            from_=MIN_OPACITY,
            to=MAX_OPACITY,
            width=46,
            height=14,
            border_width=3,
            fg_color=COLORS["surface"],
            progress_color=COLORS["text_faint"],
            button_color=COLORS["text_muted"],
            button_hover_color=COLORS["text"],
            command=self._on_opacity_change,
        )
        self._opacity_slider.set(self._opacity)
        self._opacity_slider.pack(side="left", padx=(0, 6))

        self._pin_button = IconButton(
            controls, "pin", self.toggle_pin, active=self.pinned, bg=COLORS["bg"]
        )
        self._pin_button.pack(side="left", padx=(0, 4))

        self._size_button = IconButton(controls, "size", self.cycle_size, bg=COLORS["bg"])
        self._size_button.pack(side="left", padx=(0, 4))

        self._minimize_button = IconButton(
            controls, "minimize", self.toggle_collapse, bg=COLORS["bg"]
        )
        self._minimize_button.pack(side="left", padx=(0, 6))

        self._close_button = IconButton(controls, "close", self.hide_to_tray, bg=COLORS["bg"])
        self._close_button.pack(side="left")

        # ---- hairline --------------------------------------------------
        self._hairline = ctk.CTkFrame(self, fg_color=COLORS["border"], corner_radius=0, height=1)
        self._hairline.grid(row=1, column=0, sticky="ew", padx=12)

        # ---- body ------------------------------------------------------
        self._body = ctk.CTkFrame(self, fg_color=COLORS["bg"], corner_radius=0)
        self._body.grid(row=2, column=0, sticky="nsew")
        self._body.grid_rowconfigure(0, weight=1)
        self._body.grid_columnconfigure(0, weight=1)

        self._notes_view = self._build_notes_view(self._body)
        self._tasks_view = self._build_tasks_view(self._body)
        self._notes_view.grid(row=0, column=0, sticky="nsew")
        self._tasks_view.grid(row=0, column=0, sticky="nsew")

        # The toast lives on the window, not the body, so it is visible when the
        # window is collapsed to its bar.
        self._toast = Toast(self)
        self._build_glow()

        # Drag the window from the header background. Tk events do not bubble to
        # parent widgets, so the buttons inside the header keep their own clicks.
        for widget in (self._header, tabs):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)

        self.bind("<FocusIn>", self._on_focus_in, add="+")
        self.bind("<FocusOut>", self._on_focus_out, add="+")

    def _build_notes_view(self, parent: tk.Misc) -> ctk.CTkFrame:
        view = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0)
        view.grid_rowconfigure(0, weight=1)
        view.grid_columnconfigure(0, weight=1)

        self._editor = ctk.CTkTextbox(
            view,
            fg_color=COLORS["bg"],
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=10,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            wrap="word",
            scrollbar_button_color=COLORS["surface"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        self._editor.grid(row=0, column=0, sticky="nsew", padx=12, pady=(10, 6))
        self._editor.insert("1.0", self.store.notes)
        self._tweak_editor()
        self._editor.bind("<KeyRelease>", self._on_notes_changed)

        # Placeholder sits on top of an empty editor and disappears on use.
        self._placeholder = ctk.CTkLabel(
            self._editor,
            text="Start typing…",
            text_color=COLORS["text_faint"],
            fg_color=COLORS["bg"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
        )
        self._placeholder.place(x=14, y=9)
        self._placeholder.bind("<Button-1>", self._focus_editor)
        self._editor.bind("<FocusIn>", lambda _e: self._update_placeholder())
        self._editor.bind("<FocusOut>", lambda _e: self._update_placeholder())
        self._update_placeholder()

        footer = self._make_footer(view)
        footer.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        self._notes_status = ctk.CTkLabel(
            footer, text="", anchor="w",
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self._notes_status.grid(row=0, column=0, sticky="w")

        self._copy_button = self._make_footer_button(footer, "Copy", self.copy_current)
        self._copy_button.grid(row=0, column=1, padx=(0, 6))
        self._clear_button = ConfirmButton(footer, "Clear", self.clear_notes)
        self._clear_button.grid(row=0, column=2)

        self._refresh_notes_status()
        return view

    def _build_tasks_view(self, parent: tk.Misc) -> ctk.CTkFrame:
        view = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0)
        view.grid_rowconfigure(1, weight=1)
        view.grid_columnconfigure(0, weight=1)

        entry_row = ctk.CTkFrame(view, fg_color=COLORS["bg"], corner_radius=0)
        entry_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        entry_row.grid_columnconfigure(0, weight=1)

        self._task_entry = ctk.CTkEntry(
            entry_row,
            placeholder_text="Add a task, press Enter",
            fg_color=COLORS["bg"],
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=9,
            height=30,
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self._task_entry.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self._task_entry.bind("<Return>", self._on_task_add)

        add_button = IconButton(entry_row, "plus", self._on_task_add, bg=COLORS["bg"])
        add_button.grid(row=0, column=1)

        footer = self._make_footer(view)
        footer.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 10))

        self._task_status = ctk.CTkLabel(
            footer, text="", anchor="w",
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self._task_status.grid(row=0, column=0, sticky="w")

        copy_button = self._make_footer_button(footer, "Copy", self.copy_current)
        copy_button.grid(row=0, column=1, padx=(0, 6))
        self._clear_done_button = ConfirmButton(
            footer, "Clear done", self.clear_completed, width=72
        )
        self._clear_done_button.grid(row=0, column=2)

        self._task_list = TaskList(
            view,
            self.store,
            on_change=self._refresh_task_status,
            wraplength=self._task_wraplength(),
        )
        self._task_list.grid(row=1, column=0, sticky="nsew", padx=8)
        return view

    # ------------------------------------------------------ small builders
    @staticmethod
    def _make_footer(parent: tk.Misc) -> ctk.CTkFrame:
        footer = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0, height=28)
        footer.grid_columnconfigure(0, weight=1)
        return footer

    @staticmethod
    def _make_footer_button(parent: tk.Misc, text: str,
                            command: Callable[[], None]) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            width=58,
            height=24,
            corner_radius=7,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=command,
        )

    def _tweak_editor(self) -> None:
        """Apply the few plain-Text options customtkinter does not expose."""
        try:
            inner = self._editor._textbox  # private but stable across CTk versions
            inner.configure(insertbackground=COLORS["text"],
                            selectbackground=COLORS["accent_soft"],
                            spacing1=2, spacing2=2, spacing3=2,
                            undo=True, maxundo=-1, padx=4, pady=2)
        except Exception:
            pass  # styling is cosmetic: never block startup on it

    # ------------------------------------------------------------- the glow
    def _build_glow(self) -> None:
        """Four 1 px lines along the window edge: the Hyprland-style border."""
        specs = (
            {"relx": 0, "rely": 0, "relwidth": 1, "height": 1},
            {"relx": 0, "rely": 1, "y": -1, "relwidth": 1, "height": 1},
            {"relx": 0, "rely": 0, "relheight": 1, "width": 1},
            {"relx": 1, "x": -1, "rely": 0, "relheight": 1, "width": 1},
        )
        self._edges = []
        for spec in specs:
            frame = tk.Frame(self, bg=COLORS["border"], bd=0, highlightthickness=0)
            frame.place(**spec)
            frame.lift()
            self._edges.append(frame)

    def _resting_glow(self) -> str:
        return COLORS["accent_soft"] if self.pinned else COLORS["border"]

    def _animate_glow(self, target: str) -> None:
        start = self._glow_color
        if start == target:
            return
        if self._glow_tween is not None:
            self._glow_tween.cancel()
        def frame(t: float) -> None:
            self._glow_color = mix(start, target, t)
            for edge in self._edges:
                edge.configure(bg=self._glow_color)
        self._glow_tween = Tween(self, 220, frame)

    def _on_focus_in(self, _event=None) -> None:
        self._animate_glow(COLORS["accent"])

    def _on_focus_out(self, _event=None) -> None:
        self._animate_glow(self._resting_glow())

    # ------------------------------------------------------------- geometry
    def _task_wraplength(self) -> int:
        return max(150, SIZES[self._size_key][1] - 108)

    def _restore_geometry(self) -> None:
        _label, width, height = SIZES[self._size_key]
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()

        stored = self.store.settings.get("pos")
        x = y = None
        if isinstance(stored, (list, tuple)) and len(stored) == 2:
            try:
                x, y = int(stored[0]), int(stored[1])
            except (TypeError, ValueError):
                x = y = None

        # Default to the top-right corner, and never restore onto a lost monitor.
        if (x is None or x < -width + 60 or x > screen_w - 60
                or y is None or y < 0 or y > screen_h - 80):
            x, y = screen_w - width - 40, 80

        self.geometry(f"{width}x{height}+{int(x)}+{int(y)}")

    def _clamp_to_screen(self, x: float, y: float, width: int, height: int) -> tuple:
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        x = _clamp(x, -width + 90, screen_w - 90)
        y = _clamp(y, 0, screen_h - 70)
        return x, y

    def _animate_geometry(self, width: int, height: int, x: Optional[float] = None,
                          y: Optional[float] = None, duration: int = 260,
                          on_done: Optional[Callable[[], None]] = None) -> None:
        """Tween the window size and position in one pass (60 fps, ease-out)."""
        try:
            start_w, start_h = self.winfo_width(), self.winfo_height()
            start_x, start_y = self.winfo_x(), self.winfo_y()
        except tk.TclError:
            return
        target_x = start_x if x is None else x
        target_y = start_y if y is None else y

        if self._geom_tween is not None:
            self._geom_tween.cancel()
            self._geom_tween = None

        def frame(t: float) -> None:
            try:
                self.geometry(
                    f"{round(lerp(start_w, width, t))}x{round(lerp(start_h, height, t))}"
                    f"+{round(lerp(start_x, target_x, t))}+{round(lerp(start_y, target_y, t))}"
                )
            except tk.TclError:
                pass

        def done() -> None:
            self._geom_tween = None
            if on_done is not None:
                try:
                    on_done()
                except tk.TclError:
                    pass

        self._geom_tween = Tween(self, duration, frame, done, ease=ease_out_gentle)

    def _intro(self) -> None:
        """Fade in and slide up a little: the app should not pop into place."""
        try:
            x, y = self.winfo_x(), self.winfo_y()
        except tk.TclError:
            return
        self._alpha = 0.0
        self._set_alpha(0.0)
        self._fade_alpha(self._opacity, 300)

        def frame(t: float) -> None:
            try:
                self.geometry(f"+{x}+{round(y + (1.0 - t) * 14)}")
            except tk.TclError:
                pass
        Tween(self, 280, frame, ease=ease_out_cubic)

    # ---------------------------------------------------------- drag window
    def _start_drag(self, event: tk.Event) -> None:
        if self._geom_tween is not None:
            self._geom_tween.cancel()
            self._geom_tween = None
        self._drag_offset = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _on_drag(self, event: tk.Event) -> None:
        if self._drag_offset is None:
            return
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.geometry(f"+{int(x)}+{int(y)}")

    def _end_drag(self, _event: tk.Event) -> None:
        if self._drag_offset is None:
            return
        self._drag_offset = None
        self.store.settings["pos"] = [self.winfo_x(), self.winfo_y()]
        self.store.touch()

    # ----------------------------------------------------------------- tabs
    def _select_tab(self, key: str, persist: bool = True) -> None:
        self._tab = key if key in ("notes", "tasks") else "notes"
        if self._tab == "notes":
            self._tasks_view.grid_remove()
            self._notes_view.grid()
        else:
            self._notes_view.grid_remove()
            self._tasks_view.grid()

        for name, button in self._tab_buttons.items():
            active = name == self._tab
            button.configure(text_color=COLORS["text"] if active else COLORS["text_faint"])

        self._slide_pill(0 if self._tab == "notes" else 1)

        if persist:
            self.store.settings["tab"] = self._tab
            self.store.touch()

    def _slide_pill(self, index: int) -> None:
        target = 1.0 + index * 52
        if abs(target - self._pill_x) < 0.5:
            self._pill_x = target
            self._tab_pill.place_configure(x=round(target))
            return
        start = self._pill_x
        if self._pill_tween is not None:
            self._pill_tween.cancel()
        self._pill_x = target

        def frame(t: float) -> None:
            try:
                self._tab_pill.place_configure(x=round(lerp(start, target, t)))
            except tk.TclError:
                pass
        self._pill_tween = Tween(self, 200, frame, ease=ease_out_cubic)

    # --------------------------------------------------------------- sizes
    def cycle_size(self) -> None:
        """Step Compact -> Normal -> Large -> Compact."""
        index = (SIZE_ORDER.index(self._size_key) + 1) % len(SIZE_ORDER)
        self.set_size(SIZE_ORDER[index])

    def set_size(self, key: str, animate: bool = True, announce: bool = True) -> None:
        if key not in SIZES:
            key = DEFAULT_SIZE
        label, width, height = SIZES[key]
        changed = key != self._size_key
        self._size_key = key
        self.store.settings["size"] = key
        self.store.touch()
        if announce:
            self._toast.show(f"Size: {label}", ms=1300)
        if self._collapsed or not changed:
            return

        if not animate:
            x, y = self._clamp_to_screen(
                self.winfo_x(), self.winfo_y(), width, height
            )
            self.geometry(f"{width}x{height}+{round(x)}+{round(y)}")
            self._refresh_task_layout()
            return

        # Grow or shrink around the centre, so the window feels like it breathes.
        centre_x = self.winfo_x() + self.winfo_width() / 2.0
        centre_y = self.winfo_y() + self.winfo_height() / 2.0
        x, y = self._clamp_to_screen(centre_x - width / 2.0, centre_y - height / 2.0,
                                     width, height)
        self._animate_geometry(width, height, x, y, 280, self._refresh_task_layout)

    def _refresh_task_layout(self) -> None:
        try:
            self._task_list.set_wraplength(self._task_wraplength())
        except tk.TclError:
            pass

    # ----------------------------------------------------- minimize / bar
    def toggle_collapse(self) -> None:
        if self._collapsed:
            self.expand_window()
        else:
            self.collapse_window()

    def collapse_window(self) -> None:
        """Shrink to the header bar, like rolling a window up into a pill."""
        if self._collapsed:
            return
        self._collapsed = True
        self._minimize_button.set_icon("expand")
        self._body.grid_remove()
        self._hairline.grid_remove()
        self._animate_geometry(self.winfo_width(), COLLAPSED_HEIGHT, duration=240)

    def expand_window(self) -> None:
        if not self._collapsed:
            return
        self._collapsed = False
        self._minimize_button.set_icon("minimize")
        self._hairline.grid()
        self._body.grid()
        _label, width, height = SIZES[self._size_key]
        self._animate_geometry(width, height, duration=280, on_done=self._refresh_task_layout)

    # ------------------------------------------------------------------ pin
    def toggle_pin(self) -> None:
        self.pinned = not self.pinned
        self._apply_pin()
        self.store.settings["pinned"] = self.pinned
        self.store.touch()
        self._toast.show("Pinned on top" if self.pinned else "Unpinned")

    def _apply_pin(self) -> None:
        try:
            self.attributes("-topmost", bool(self.pinned))
        except tk.TclError:
            pass
        self._pin_button.set_active(self.pinned)
        if self.focus_get() is None:
            self._animate_glow(self._resting_glow())

    # -------------------------------------------------------------- opacity
    def _on_opacity_change(self, value: float) -> None:
        self._opacity = _clamp(float(value), MIN_OPACITY, MAX_OPACITY)
        self._apply_opacity()
        self.store.settings["opacity"] = round(self._opacity, 3)
        self.store.touch()

    def _apply_opacity(self) -> None:
        if self._alpha_tween is not None:
            self._alpha_tween.cancel()
            self._alpha_tween = None
        self._alpha = self._opacity
        self._set_alpha(self._opacity)

    def _set_alpha(self, value: float) -> None:
        try:
            self.attributes("-alpha", round(clamp(value, 0.0, 1.0), 3))
        except tk.TclError:
            pass

    def _fade_alpha(self, target: float, duration: int = 220,
                    on_done: Optional[Callable[[], None]] = None) -> None:
        start = self._alpha
        target = clamp(target, 0.0, 1.0)
        if self._alpha_tween is not None:
            self._alpha_tween.cancel()
            self._alpha_tween = None
        if abs(target - start) < 0.005:
            self._alpha = target
            self._set_alpha(target)
            if on_done is not None:
                on_done()
            return

        def frame(t: float) -> None:
            self._alpha = lerp(start, target, t)
            self._set_alpha(self._alpha)

        def done() -> None:
            self._alpha_tween = None
            self._alpha = target
            self._set_alpha(target)
            if on_done is not None:
                try:
                    on_done()
                except tk.TclError:
                    pass

        self._alpha_tween = Tween(self, duration, frame, done, ease=ease_out_cubic)

    # ----------------------------------------------------------------- notes
    def _focus_editor(self, _event=None) -> None:
        self._editor.focus_set()
        self._update_placeholder()

    def _update_placeholder(self) -> None:
        try:
            content = self._editor.get("1.0", "end-1c")
        except Exception:
            return
        if content.strip():
            self._placeholder.place_forget()
            return
        try:
            self._placeholder.place(x=14, y=9)
            self._placeholder.lift()
        except Exception:
            pass

    def _on_notes_changed(self, _event=None) -> None:
        text = self._editor.get("1.0", "end-1c")
        if text != self.store.notes:
            self.store.notes = text  # setter starts the 500 ms debounce
            self._set_notes_status("Saving…")
        self._update_placeholder()

    def _set_notes_status(self, text: str, warn: bool = False) -> None:
        self._notes_status.configure(
            text=text,
            text_color=COLORS["danger"] if warn else COLORS["text_faint"],
        )

    def _refresh_notes_status(self) -> None:
        words = len(self.store.notes.split())
        when = ""
        if self.store.last_saved:
            when = " · saved " + time.strftime("%H:%M", time.localtime(self.store.last_saved))
        self._set_notes_status(f"{words} words{when}", warn=self.store.last_error is not None)

    # ----------------------------------------------------------------- tasks
    def _on_task_add(self, _event=None):
        text = self._task_entry.get()
        if self._task_list.add(text):
            self._task_entry.delete(0, "end")
        self._task_entry.focus_set()
        return "break"  # stop the Enter key from doing anything else

    def _refresh_task_status(self) -> None:
        done, total = self.store.counts()
        if total == 0:
            self._task_status.configure(text="No tasks yet")
        else:
            self._task_status.configure(text=f"{done} of {total} done")

    # ------------------------------------------------------------------ copy
    def copy_current(self) -> None:
        if self._tab == "notes":
            text = self._editor.get("1.0", "end-1c")
        else:
            text = "\n".join(
                f"[{'x' if task.get('done') else ' '}] {task.get('text', '')}"
                for task in self.store.tasks
            )
        if not text.strip():
            self._toast.show("Nothing to copy")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()  # hand the data to Windows before returning
        except tk.TclError:
            self._toast.show("Clipboard unavailable")
            return
        self._toast.show("Copied!", ms=1200)

    # ----------------------------------------------------------------- clear
    def clear_notes(self) -> None:
        self._editor.delete("1.0", "end")
        self.store.notes = ""
        self._update_placeholder()
        self._refresh_notes_status()
        self._toast.show("Note cleared")

    def clear_completed(self) -> None:
        removed = self._task_list.clear_completed()
        self._toast.show(f"{removed} cleared" if removed else "Nothing completed yet")

    # ------------------------------------------------------------ auto-save
    def _on_state_saved(self, ok: bool, error: Optional[str]) -> None:
        """Called from the writer thread: hand the result to the Tk thread."""
        self.post(self._after_state_saved, ok, error)

    def _after_state_saved(self, ok: bool, error: Optional[str]) -> None:
        if ok:
            self._refresh_notes_status()
        else:
            self._set_notes_status("⚠ Not saved", warn=True)
            if error:
                print(f"Auto-save failed: {error}")

    def _periodic_flush(self) -> None:
        """Safety net: write any pending change every 30 s even if the user idles."""
        self.store.flush()
        self.after(30000, self._periodic_flush)

    def _persist_all(self) -> None:
        settings = self.store.settings
        settings["pinned"] = bool(self.pinned)
        settings["opacity"] = round(self._opacity, 3)
        settings["tab"] = self._tab
        settings["size"] = self._size_key
        try:
            settings["pos"] = [self.winfo_x(), self.winfo_y()]
        except tk.TclError:
            pass
        try:
            self.store.notes = self._editor.get("1.0", "end-1c")
        except tk.TclError:
            pass
        self.store.flush()

    # ---------------------------------------------------------- show / hide
    def toggle_visibility(self) -> None:
        if self.winfo_ismapped():
            self.hide_to_tray()
        else:
            self.show_window()

    def show_window(self) -> None:
        was_hidden = not self.winfo_ismapped()
        self.deiconify()
        self._apply_pin()
        if was_hidden:
            # Fade in instead of appearing all at once.
            self._alpha = 0.0
            self._set_alpha(0.0)
            self._fade_alpha(self._opacity, 200)
        else:
            self._apply_opacity()
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass
        if self._tab == "notes":
            self._editor.focus_set()
        else:
            self._task_entry.focus_set()

    def hide_to_tray(self) -> None:
        self._persist_all()
        # Without a tray icon or a hotkey there is no way back: quit instead of
        # leaving an invisible window running in the background.
        tray_ok = self._tray is not None and self._tray.available
        hotkey_ok = self._hotkey is not None and self._hotkey.active_hotkey is not None
        if not tray_ok and not hotkey_ok:
            self.quit_app()
            return
        self._fade_alpha(0.0, 150, self._withdraw)

    def _withdraw(self) -> None:
        self._alpha = 0.0
        try:
            self.withdraw()
        except tk.TclError:
            pass

    def quit_app(self) -> None:
        self._persist_all()
        for tween in (self._geom_tween, self._alpha_tween, self._glow_tween, self._pill_tween):
            if tween is not None:
                tween.cancel()
        if self._hotkey is not None:
            self._hotkey.stop()
        if self._tray is not None:
            self._tray.stop()
        try:
            self.destroy()
        except Exception:
            pass

    # ------------------------------------------------------- thread plumbing
    def post(self, function: Callable[..., None], *args: Any) -> None:
        """Queue a callable for the Tk main thread (safe from any thread)."""
        self._queue.put((function, args))

    def _pump_queue(self) -> None:
        try:
            while True:
                function, args = self._queue.get_nowait()
                try:
                    function(*args)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        self.after(80, self._pump_queue)

    # -------------------------------------------------------------- services
    def _start_services(self) -> None:
        self._tray = TrayController(self)
        if not self._tray.start():
            self._pending_messages.append(
                self._tray.error or "Tray icon unavailable: use the app window instead."
            )

        self._hotkey = HotkeyManager(lambda: self.post(self.toggle_visibility), HOTKEY)
        if not self._hotkey.start():
            self._pending_messages.append(
                "Global hotkey unavailable (another app may own it). Use the tray icon instead."
            )
        elif self._hotkey.active_hotkey != HOTKEY:
            self._pending_messages.append(
                f"{HOTKEY} was taken, so {self._hotkey.active_hotkey} was registered instead."
            )

    def _show_pending_messages(self) -> None:
        for index, message in enumerate(self._pending_messages):
            self.after(index * 1200, lambda m=message: self._toast.show(m, ms=3400))
        self._pending_messages.clear()


def main() -> None:
    """Start the app, reporting a readable error instead of a silent crash."""
    try:
        app = QuickNotesApp()
    except Exception:
        traceback.print_exc()
        try:
            from tkinter import messagebox

            messagebox.showerror(
                APP_NAME,
                "Quick Floating Notes could not start. See the console output for details.",
            )
        except Exception:
            pass
        raise
    app.mainloop()
