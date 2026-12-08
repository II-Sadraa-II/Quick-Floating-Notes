"""The main window: a frameless, always-on-top scratchpad for Windows.

Structure
---------
header   : sliding SegmentedTabs (Notes | Tasks), drag bar, theme swatch, palette, pin, size, collapse, close
hairline : 1 px divider (turns into an animated 2 px accent progress bar on Tasks)
body     : optional SearchBar + Notes view (note tabs + elevated Markdown card) or Tasks view (elevated task cards)
footer   : live save indicator dot, word/task stats, opacity badge, Find, Copy, Clear
"""

from __future__ import annotations

import math
import queue
import time
import tkinter as tk
import traceback
from typing import Any, Callable, Dict, List, Optional, Tuple

import customtkinter as ctk

from .anim import Tween, clamp, ease_out_cubic, ease_out_quart, lerp, mix
from .config import (
    APP_NAME,
    COLLAPSED_HEIGHT,
    COLORS,
    DEFAULT_FONT_SIZE,
    DEFAULT_SIZE,
    DEFAULT_THEME,
    FONT_FAMILY,
    FONT_MONO,
    HOTKEY,
    MAX_FONT_SIZE,
    MAX_OPACITY,
    MAX_WINDOW_HEIGHT,
    MAX_WINDOW_WIDTH,
    MIN_FONT_SIZE,
    MIN_OPACITY,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    SNAP_THRESHOLD,
    apply_theme,
    data_dir,
    resolve_ui_fonts,
    size_keys,
    size_presets,
    theme_keys,
    theme_label,
    theme_mode,
)
from .markdown import MarkdownEditorHelper
from .platform_utils import (
    apply_dwm_border_color,
    apply_immersive_dark_mode,
    apply_rounded_corners,
    enable_drop_shadow,
    get_monitor_work_area,
    get_virtual_screen_bounds,
    open_folder,
    set_click_through,
)
from .storage import Store
from .tasklist import TaskList
from .tray import HotkeyManager, TrayController
from .widgets import (
    CommandItem,
    CommandPalette,
    ConfirmButton,
    IconButton,
    SearchBar,
    SegmentedTabs,
    ThemeStudio,
    Toast,
    attach_tooltip,
)

SIZES = size_presets()
SIZE_ORDER = size_keys()


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class QuickNotesApp(ctk.CTk):
    """The application window."""

    def __init__(self) -> None:
        super().__init__()

        resolve_ui_fonts(self)

        # ---------------------------------------------------------- state
        self.store = Store(on_saved=self._on_state_saved)
        self.store.load()
        settings = self.store.settings

        self.theme_key = apply_theme(str(settings.get("theme", DEFAULT_THEME)))
        ctk.set_appearance_mode(theme_mode(self.theme_key))

        self.pinned = bool(settings.get("pinned", True))
        self.ghost_mode = False
        self._auto_shade = bool(settings.get("auto_shade", False))
        self._mono_mode = bool(settings.get("mono_mode", False))
        self._markdown_hl = bool(settings.get("markdown_hl", True))
        self._font_size = int(settings.get("font_size", DEFAULT_FONT_SIZE))

        try:
            stored_opacity = float(settings.get("opacity", 0.95))
        except (TypeError, ValueError):
            stored_opacity = 0.95
        self._opacity = _clamp(stored_opacity, MIN_OPACITY, MAX_OPACITY)
        self._alpha = self._opacity

        stored_size = settings.get("size")
        self._size_key = stored_size if stored_size in SIZES else DEFAULT_SIZE
        self._custom_size: Optional[Tuple[int, int]] = None
        if isinstance(settings.get("custom_size"), list) and len(settings["custom_size"]) == 2:
            self._custom_size = (int(settings["custom_size"][0]), int(settings["custom_size"][1]))

        self._tab = "tasks" if settings.get("tab") == "tasks" else "notes"
        self._collapsed = False

        self._queue: queue.Queue = queue.Queue()
        self._drag_offset: Optional[Tuple[int, int]] = None
        self._resize_start: Optional[Tuple[int, int, int, int]] = None
        self._tray: Optional[TrayController] = None
        self._hotkey: Optional[HotkeyManager] = None
        self._pending_messages: list = list(self.store.problems)

        # Animation & debounce handles
        self._geom_tween: Optional[Tween] = None
        self._alpha_tween: Optional[Tween] = None
        self._glow_tween: Optional[Tween] = None
        self._theme_tween: Optional[Tween] = None
        self._progress_tween: Optional[Tween] = None
        self._md_job: Optional[str] = None
        self._shade_job: Optional[str] = None
        self._type_glow_job: Optional[str] = None
        self._type_glow_tween: Optional[Tween] = None
        self._editor_border_color = COLORS["border"]
        self._glow_color = COLORS["border"]
        self._progress_ratio = 0.0
        self._last_task_done = -1
        self._search_open = False
        self._note_rename_entry: Optional[ctk.CTkEntry] = None

        # ------------------------------------------------------------ build
        self._build_window()
        self._build_ui()
        self._restore_geometry()
        self._apply_pin()
        self._apply_opacity()
        self._select_tab(self._tab, persist=False, animate=False)
        self._bind_shortcuts()
        self._pump_queue()

        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.after(20, self._apply_win11_chrome)
        self.after(30, self._start_services)
        self.after(800, self._show_pending_messages)
        self.after(30000, self._periodic_flush)
        self.after(40, self._intro)

    def _win_scale(self) -> float:
        try:
            return max(0.5, float(ctk.ScalingTracker.get_window_scaling(self)))
        except Exception:
            return 1.0

    def _logical_size(self) -> Tuple[int, int]:
        scale = self._win_scale()
        w = max(MIN_WINDOW_WIDTH, round(self.winfo_width() / scale))
        h = max(COLLAPSED_HEIGHT, round(self.winfo_height() / scale))
        return w, h

    def _collapsed_logical_height(self) -> int:
        try:
            scale = self._win_scale()
            req = self._header.winfo_reqheight() / scale
            return max(COLLAPSED_HEIGHT, round(req + 10))
        except Exception:
            return COLLAPSED_HEIGHT

    def _current_target_size(self) -> Tuple[int, int]:
        if self._custom_size is not None:
            return self._custom_size
        _label, w, h = SIZES[self._size_key]
        return w, h

    def _apply_win11_chrome(self) -> None:
        apply_rounded_corners(self)
        enable_drop_shadow(self)
        apply_immersive_dark_mode(self, theme_mode(self.theme_key) == "dark")
        apply_dwm_border_color(self, self._glow_color)

    # ------------------------------------------------------------- window
    def _build_window(self) -> None:
        self.title(APP_NAME)
        self.configure(fg_color=COLORS["bg"])
        width, height = self._current_target_size()
        self.geometry(f"{width}x{height}")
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
        self._header.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 2))
        self._header.grid_propagate(False)
        self._header.grid_columnconfigure(1, weight=1)

        self._tabs = SegmentedTabs(
            self._header,
            (("notes", "Notes"), ("tasks", "Tasks")),
            on_select=lambda k: self._select_tab(k),
            width=114,
            height=30,
        )
        self._tabs.grid(row=0, column=0, sticky="w", pady=7)

        # Collapsed summary pill shown only while rolled up (native tk.Label avoids CTk resize flash)
        self._collapsed_badge = tk.Label(
            self._header,
            text="",
            bg=COLORS["bg"],
            fg=COLORS["text_faint"],
            font=(FONT_FAMILY, 10),
            anchor="center",
        )

        self._controls = ctk.CTkFrame(self._header, fg_color=COLORS["bg"], corner_radius=0)
        self._controls.grid(row=0, column=2, sticky="e", pady=7)

        self._theme_button = IconButton(
            self._controls,
            "swatch",
            self.toggle_theme_studio,
            size=25,
            bg=COLORS["bg"],
            fg=COLORS["accent"],
            active_fg=COLORS["accent"],
            tooltip="Themes & Appearance (Ctrl+T)",
        )
        self._theme_button.pack(side="left", padx=(0, 2))

        self._palette_button = IconButton(
            self._controls, "command", self.toggle_palette, size=25, bg=COLORS["bg"],
            tooltip="Command palette (Ctrl+K)",
        )
        self._palette_button.pack(side="left", padx=(0, 2))

        self._pin_button = IconButton(
            self._controls, "pin", self.toggle_pin, active=self.pinned, size=25, bg=COLORS["bg"],
            tooltip="Always on top (Ctrl+Shift+P)",
        )
        self._pin_button.pack(side="left", padx=(0, 2))

        self._size_button = IconButton(
            self._controls, "size", self.cycle_size, size=25, bg=COLORS["bg"],
            tooltip="Cycle size preset",
        )
        self._size_button.pack(side="left", padx=(0, 2))

        self._minimize_button = IconButton(
            self._controls, "minimize", self.toggle_collapse, size=25, bg=COLORS["bg"],
            tooltip="Collapse to bar (double-click header)",
        )
        self._minimize_button.pack(side="left", padx=(0, 2))

        self._close_button = IconButton(
            self._controls, "close", self.hide_to_tray, size=25, bg=COLORS["bg"],
            tooltip="Hide to tray (Ctrl+Shift+N)",
        )
        self._close_button.pack(side="left")

        # ---- hairline + task progress bar ------------------------------
        self._hairline_wrap = ctk.CTkFrame(
            self, fg_color=COLORS["border"], corner_radius=0, height=2
        )
        self._hairline_wrap.grid(row=1, column=0, sticky="ew", padx=14)
        self._hairline_wrap.grid_propagate(False)
        self._progress_fill = ctk.CTkFrame(
            self._hairline_wrap, fg_color=COLORS["accent"], corner_radius=0, height=2
        )

        # ---- body ------------------------------------------------------
        self._body = ctk.CTkFrame(self, fg_color=COLORS["bg"], corner_radius=0)
        self._body.grid(row=2, column=0, sticky="nsew")
        self._body.grid_rowconfigure(1, weight=1)
        self._body.grid_columnconfigure(0, weight=1)

        self._search_bar = SearchBar(
            self._body, on_query=self._on_search_query, on_close=self.close_search
        )
        self._notes_view = self._build_notes_view(self._body)
        self._tasks_view = self._build_tasks_view(self._body)
        self._notes_view.grid(row=1, column=0, sticky="nsew")
        self._tasks_view.grid(row=1, column=0, sticky="nsew")

        # Overlays & chrome
        self._theme_studio = ThemeStudio(
            self,
            on_select_theme=self.set_theme,
            on_opacity_change=self._on_opacity_change,
            on_step_font=self.step_font_size,
            on_toggle_mono=self.toggle_mono_mode,
            on_toggle_md=self.toggle_markdown_hl,
            on_toggle_ghost=self.toggle_ghost_mode,
            on_toggle_shade=self.toggle_auto_shade,
            state_provider=self._studio_state,
            on_dismiss=self._focus_active_input,
        )
        self._palette = CommandPalette(
            self, items_provider=self._build_commands, on_dismiss=self._focus_active_input
        )
        self._toast = Toast(self)
        self._build_resize_grip()
        self._build_glow()
        tk.Misc.lift(self._grip)

        for widget in (self._header, self._collapsed_badge):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)
            widget.bind("<Double-Button-1>", lambda _e: self.toggle_collapse())

        self.bind("<Button-1>", self._on_global_click, add="+")
        self.bind("<FocusIn>", self._on_focus_in, add="+")
        self.bind("<FocusOut>", self._on_focus_out, add="+")

    @staticmethod
    def _is_descendant(widget: Any, ancestor: tk.Misc) -> bool:
        while widget is not None:
            if widget is ancestor:
                return True
            widget = getattr(widget, "master", None)
        return False

    def _on_global_click(self, event: tk.Event) -> None:
        target = getattr(event, "widget", None)
        if self._theme_studio.is_open:
            if not self._is_descendant(target, self._theme_studio) and not self._is_descendant(target, self._theme_button):
                self._theme_studio.hide()
        if self._palette.is_open:
            if not self._is_descendant(target, self._palette) and not self._is_descendant(target, self._palette_button):
                self._palette.hide()

    # --------------------------------------------------------- notes view
    def _build_notes_view(self, parent: tk.Misc) -> ctk.CTkFrame:
        view = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0)
        view.grid_rowconfigure(1, weight=1)
        view.grid_columnconfigure(0, weight=1)

        # Multi-note switcher bar
        self._note_bar = ctk.CTkFrame(view, fg_color=COLORS["bg"], corner_radius=0, height=28)
        self._note_bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 2))
        self._note_bar.grid_propagate(False)
        self._note_bar.grid_columnconfigure(0, weight=1)

        self._note_chips_frame = ctk.CTkFrame(self._note_bar, fg_color=COLORS["bg"], corner_radius=0)
        self._note_chips_frame.grid(row=0, column=0, sticky="ew")

        self._add_note_btn = IconButton(
            self._note_bar, "plus", self.create_new_note, size=22,
            bg=COLORS["bg"], tooltip="New note page (Ctrl+N)",
        )
        self._add_note_btn.grid(row=0, column=1, padx=(4, 0))

        # Elevated editor card
        card_bg = COLORS.get("surface_card", COLORS["bg"])
        self._editor = ctk.CTkTextbox(
            view,
            fg_color=card_bg,
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=12,
            text_color=COLORS["text"],
            font=ctk.CTkFont(
                family=FONT_MONO if self._mono_mode else FONT_FAMILY,
                size=self._font_size,
            ),
            wrap="word",
            scrollbar_button_color=COLORS["surface"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        self._editor.grid(row=1, column=0, sticky="nsew", padx=14, pady=(4, 8))
        self._editor.insert("1.0", self.store.notes)

        self._md = MarkdownEditorHelper(self._editor)
        self._tweak_editor()
        self._md.configure_style(self._font_size, self._mono_mode, self._markdown_hl)
        self._md.highlight()

        self._placeholder = ctk.CTkLabel(
            self._editor,
            text="Jot something down…  (Markdown · Ctrl+K)",
            text_color=COLORS["text_faint"],
            fg_color=card_bg,
            font=ctk.CTkFont(family=FONT_FAMILY, size=self._font_size),
        )
        self._placeholder.place(x=18, y=12)
        self._placeholder.bind("<Button-1>", self._focus_editor)

        inner = getattr(self._editor, "_textbox", None)
        if inner is not None:
            inner.bind("<KeyRelease>", self._on_notes_changed, add="+")
            inner.bind("<<Paste>>", lambda _e: self.after(10, self._on_notes_changed), add="+")
            inner.bind("<<Cut>>", lambda _e: self.after(10, self._on_notes_changed), add="+")
            inner.bind("<<Undo>>", lambda _e: self.after(10, self._on_notes_changed), add="+")
            inner.bind("<<Redo>>", lambda _e: self.after(10, self._on_notes_changed), add="+")
            inner.bind("<Return>", lambda _e: self._on_editor_return())
            inner.bind("<Control-b>", lambda _e: self._wrap_md("**"))
            inner.bind("<Control-i>", lambda _e: self._wrap_md("*"))
            inner.bind("<Control-grave>", lambda _e: self._wrap_md("`"))
            inner.bind("<Control-Return>", lambda _e: self._toggle_md_checkbox())
            inner.bind("<FocusIn>", lambda _e: self._update_placeholder(), add="+")
            inner.bind("<FocusOut>", lambda _e: self._update_placeholder(), add="+")
        else:
            self._editor.bind("<KeyRelease>", self._on_notes_changed)

        self._update_placeholder()

        self._notes_footer = self._make_footer(view)
        self._notes_footer.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 11))

        self._status_wrap = ctk.CTkFrame(self._notes_footer, fg_color=COLORS["bg"], corner_radius=0)
        self._status_wrap.grid(row=0, column=0, sticky="w")

        self._status_dot = ctk.CTkLabel(
            self._status_wrap, text="●", text_color=COLORS["success"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=9),
        )
        self._status_dot.pack(side="left", padx=(0, 5))

        self._notes_status = ctk.CTkLabel(
            self._status_wrap, text="", anchor="w",
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self._notes_status.pack(side="left")

        self._opacity_pill_notes = self._make_opacity_pill(self._notes_footer)
        self._opacity_pill_notes.grid(row=0, column=1, padx=(0, 4))

        self._search_btn_notes = IconButton(
            self._notes_footer, "search", self.open_search, size=24, bg=COLORS["bg"],
            tooltip="Find in note (Ctrl+F)",
        )
        self._search_btn_notes.grid(row=0, column=2, padx=(0, 4))

        self._copy_button = self._make_footer_button(self._notes_footer, "Copy", self.copy_current)
        self._copy_button.grid(row=0, column=3, padx=(0, 5))
        self._clear_button = ConfirmButton(self._notes_footer, "Clear", self.clear_notes, width=52)
        self._clear_button.grid(row=0, column=4)

        self._rebuild_note_chips()
        self._refresh_notes_status()
        return view

    # --------------------------------------------------------- tasks view
    def _build_tasks_view(self, parent: tk.Misc) -> ctk.CTkFrame:
        view = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0)
        view.grid_rowconfigure(2, weight=1)
        view.grid_columnconfigure(0, weight=1)

        self._tasks_entry_row = ctk.CTkFrame(view, fg_color=COLORS["bg"], corner_radius=0)
        self._tasks_entry_row.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        self._tasks_entry_row.grid_columnconfigure(0, weight=1)

        card_bg = COLORS.get("surface_card", COLORS["bg"])
        self._task_entry = ctk.CTkEntry(
            self._tasks_entry_row,
            placeholder_text="Add a task…  ('! ' for priority)",
            fg_color=card_bg,
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=10,
            height=34,
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self._task_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self._task_entry.bind("<Return>", self._on_task_add)

        self._task_add_btn = IconButton(
            self._tasks_entry_row, "plus", self._on_task_add, size=28, bg=COLORS["bg"], tooltip="Add task"
        )
        self._task_add_btn.grid(row=0, column=1)

        # Filter pills: All | Active | Done
        self._filter_bar = ctk.CTkFrame(view, fg_color=COLORS["bg"], corner_radius=0, height=24)
        self._filter_bar.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 4))
        self._filter_buttons: Dict[str, ctk.CTkButton] = {}
        for fkey, flabel in (("all", "All"), ("active", "Active"), ("done", "Done")):
            btn = ctk.CTkButton(
                self._filter_bar,
                text=flabel,
                width=48,
                height=21,
                corner_radius=7,
                fg_color="transparent",
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_faint"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=lambda m=fkey: self._set_task_filter(m),
            )
            btn.pack(side="left", padx=(0, 4))
            self._filter_buttons[fkey] = btn

        self._tasks_footer = self._make_footer(view)
        self._tasks_footer.grid(row=3, column=0, sticky="ew", padx=14, pady=(6, 11))

        self._task_status = ctk.CTkLabel(
            self._tasks_footer, text="", anchor="w",
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self._task_status.grid(row=0, column=0, sticky="w")

        self._opacity_pill_tasks = self._make_opacity_pill(self._tasks_footer)
        self._opacity_pill_tasks.grid(row=0, column=1, padx=(0, 4))

        self._search_btn_tasks = IconButton(
            self._tasks_footer, "search", self.open_search, size=24, bg=COLORS["bg"],
            tooltip="Filter tasks (Ctrl+F)",
        )
        self._search_btn_tasks.grid(row=0, column=2, padx=(0, 4))

        self._task_copy_button = self._make_footer_button(self._tasks_footer, "Copy", self.copy_current)
        self._task_copy_button.grid(row=0, column=3, padx=(0, 5))
        self._clear_done_button = ConfirmButton(
            self._tasks_footer, "Clear done", self.clear_completed, width=72
        )
        self._clear_done_button.grid(row=0, column=4)

        self._task_list = TaskList(
            view,
            self.store,
            on_change=self._refresh_task_status,
            wraplength=self._task_wraplength(),
            font_size=self._font_size,
        )
        self._task_list.grid(row=2, column=0, sticky="nsew", padx=10)

        self._refresh_filter_buttons()
        self._refresh_task_status()
        return view

    # ------------------------------------------------------ small builders
    def _make_opacity_pill(self, parent: tk.Misc) -> ctk.CTkButton:
        btn = ctk.CTkButton(
            parent,
            text=f"{round(self._opacity * 100)}%",
            width=36,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["surface"],
            text_color=COLORS["text_faint"],
            font=ctk.CTkFont(family=FONT_MONO, size=10),
            command=self.toggle_theme_studio,
        )
        btn.bind("<MouseWheel>", self._on_opacity_wheel)
        attach_tooltip(btn, "Scroll to adjust opacity · Click for Appearance")
        return btn

    def _on_opacity_wheel(self, event: tk.Event) -> None:
        step = 0.05 if event.delta > 0 else -0.05
        self._on_opacity_change(self._opacity + step)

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
            width=50,
            height=24,
            corner_radius=7,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=command,
        )

    def _tweak_editor(self) -> None:
        try:
            inner = self._editor._textbox
            inner.configure(
                insertbackground=COLORS["text"],
                selectbackground=COLORS["accent_soft"],
                spacing1=3, spacing2=3, spacing3=3,
                undo=True, maxundo=-1, padx=8, pady=6,
            )
        except Exception:
            pass

    # ---------------------------------------------------- corner resize grip
    def _build_resize_grip(self) -> None:
        self._grip = tk.Canvas(
            self, width=12, height=12, bg=COLORS["bg"],
            highlightthickness=0, bd=0, cursor="size_nw_se",
        )
        self._paint_grip()
        self._grip.place(relx=1.0, rely=1.0, x=-3, y=-3, anchor="se")
        self._grip.bind("<Button-1>", self._start_resize)
        self._grip.bind("<B1-Motion>", self._on_resize)
        self._grip.bind("<ButtonRelease-1>", self._end_resize)

    def _paint_grip(self) -> None:
        self._grip.delete("all")
        self._grip.configure(bg=COLORS["bg"])
        c = COLORS["text_faint"]
        for x, y in ((9, 3), (6, 6), (9, 6), (3, 9), (6, 9), (9, 9)):
            self._grip.create_oval(x, y, x + 1.5, y + 1.5, fill=c, outline="")

    def _start_resize(self, event: tk.Event) -> None:
        if self._collapsed:
            return
        if self._geom_tween is not None:
            self._geom_tween.cancel()
            self._geom_tween = None
        lw, lh = self._logical_size()
        self._resize_start = (event.x_root, event.y_root, lw, lh)

    def _on_resize(self, event: tk.Event) -> None:
        if self._resize_start is None or self._collapsed:
            return
        scale = self._win_scale()
        x0, y0, w0, h0 = self._resize_start
        dw = (event.x_root - x0) / scale
        dh = (event.y_root - y0) / scale
        nw = int(_clamp(w0 + dw, MIN_WINDOW_WIDTH, MAX_WINDOW_WIDTH))
        nh = int(_clamp(h0 + dh, MIN_WINDOW_HEIGHT, MAX_WINDOW_HEIGHT))
        self.geometry(f"{nw}x{nh}")

    def _end_resize(self, _event: tk.Event) -> None:
        if self._resize_start is None:
            return
        self._resize_start = None
        w, h = self._logical_size()
        self._custom_size = (w, h)
        self.store.settings["custom_size"] = [w, h]
        self.store.touch()
        self._refresh_task_layout()
        self._rebuild_note_chips()

    # ------------------------------------------------------------- the glow
    def _build_glow(self) -> None:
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

    def _animate_glow(self, target: str, duration: int = 220) -> None:
        start = self._glow_color
        if start == target:
            return
        if self._glow_tween is not None:
            self._glow_tween.cancel()

        def frame(t: float) -> None:
            self._glow_color = mix(start, target, t)
            for edge in self._edges:
                edge.configure(bg=self._glow_color)

        def done() -> None:
            self._glow_tween = None
            apply_dwm_border_color(self, self._glow_color)

        self._glow_tween = Tween(self, duration, frame, done)

    def _pulse_celebration_glow(self) -> None:
        """Flash emerald success glow along edges + progress bar when all tasks complete."""
        prev = self._glow_color
        success = COLORS["success"]
        if self._glow_tween is not None:
            self._glow_tween.cancel()

        def frame(t: float) -> None:
            # Peak at t=0.35 then settle back to resting/focus glow
            blend = (t / 0.35) if t < 0.35 else max(0.0, 1.0 - (t - 0.35) / 0.65)
            col = mix(prev, success, blend)
            self._glow_color = col
            for edge in self._edges:
                edge.configure(bg=col)
            self._progress_fill.configure(fg_color=mix(COLORS["accent"], success, blend))

        def done() -> None:
            self._glow_tween = None
            target = COLORS["accent"] if self.focus_get() is not None else self._resting_glow()
            self._animate_glow(target, 220)

        self._glow_tween = Tween(self, 650, frame, done, ease=ease_out_cubic)

    def _on_focus_in(self, _event=None) -> None:
        if self._shade_job is not None:
            try:
                self.after_cancel(self._shade_job)
            except Exception:
                pass
            self._shade_job = None
        self._animate_glow(COLORS["accent"])
        if self._auto_shade and self._collapsed:
            self.expand_window()

    def _on_focus_out(self, _event=None) -> None:
        self._animate_glow(self._resting_glow())
        if (
            self._auto_shade
            and not self._collapsed
            and not self._palette.is_open
            and not self._theme_studio.is_open
        ):
            self._shade_job = self.after(180, self._check_auto_shade)

    def _check_auto_shade(self) -> None:
        self._shade_job = None
        if self._auto_shade and self.focus_get() is None and not self._collapsed:
            self.collapse_window()

    # ------------------------------------------------------------ shortcuts
    def _bind_shortcuts(self) -> None:
        self.bind("<Control-k>", lambda _e: self._intercept(self.toggle_palette))
        self.bind("<Control-K>", lambda _e: self._intercept(self.toggle_palette))
        self.bind("<Control-t>", lambda _e: self._intercept(self.toggle_theme_studio))
        self.bind("<Control-T>", lambda _e: self._intercept(self.toggle_theme_studio))
        self.bind("<Control-f>", lambda _e: self._intercept(self.open_search))
        self.bind("<Control-F>", lambda _e: self._intercept(self.open_search))
        self.bind("<Control-n>", lambda _e: self._intercept(self.create_new_note))
        self.bind("<Control-N>", lambda _e: self._intercept(self.create_new_note))
        self.bind("<Control-Tab>", lambda _e: self._intercept(self._cycle_tab))
        self.bind("<Control-Shift-P>", lambda _e: self._intercept(self.toggle_pin))
        self.bind("<Control-Shift-p>", lambda _e: self._intercept(self.toggle_pin))
        self.bind("<Control-Shift-D>", lambda _e: self._intercept(self.insert_timestamp))
        self.bind("<Control-Shift-d>", lambda _e: self._intercept(self.insert_timestamp))
        self.bind("<Control-equal>", lambda _e: self._intercept(lambda: self.step_font_size(1)))
        self.bind("<Control-plus>", lambda _e: self._intercept(lambda: self.step_font_size(1)))
        self.bind("<Control-minus>", lambda _e: self._intercept(lambda: self.step_font_size(-1)))
        self.bind("<Control-0>", lambda _e: self._intercept(lambda: self.set_font_size(DEFAULT_FONT_SIZE)))
        self.bind("<Escape>", self._on_escape)

    @staticmethod
    def _intercept(fn: Callable[[], Any]) -> str:
        fn()
        return "break"

    def _on_escape(self, _event=None) -> Optional[str]:
        if self._theme_studio.is_open:
            self._theme_studio.hide()
            return "break"
        if self._palette.is_open:
            self._palette.hide()
            return "break"
        if self._search_open:
            self.close_search()
            return "break"
        return None

    def _cycle_tab(self) -> None:
        self._select_tab("tasks" if self._tab == "notes" else "notes")

    # ------------------------------------------------------------- geometry
    def _task_wraplength(self) -> int:
        try:
            w, _h = self._logical_size()
            if w <= 10:
                w = self._current_target_size()[0]
        except tk.TclError:
            w = self._current_target_size()[0]
        return max(130, w - 134)

    def _restore_geometry(self) -> None:
        width, height = self._current_target_size()
        vx, vy, vw, vh = get_virtual_screen_bounds(self)
        sw, _sh = self.winfo_screenwidth(), self.winfo_screenheight()

        stored = self.store.settings.get("pos")
        x = y = None
        if isinstance(stored, (list, tuple)) and len(stored) == 2:
            try:
                x, y = int(stored[0]), int(stored[1])
            except (TypeError, ValueError):
                x = y = None

        if (x is None or x < vx - width + 60 or x > vx + vw - 60
                or y is None or y < vy - 10 or y > vy + vh - 60):
            x, y = sw - width - 40, 80

        self.geometry(f"{width}x{height}+{int(x)}+{int(y)}")

    def _clamp_to_screen(self, x: float, y: float, width: int, height: int) -> Tuple[float, float]:
        vx, vy, vw, vh = get_virtual_screen_bounds(self)
        x = _clamp(x, vx - width + 90, vx + vw - 90)
        y = _clamp(y, vy, vy + vh - 70)
        return x, y

    def _animate_geometry(self, width: int, height: int, x: Optional[float] = None,
                          y: Optional[float] = None, duration: int = 210,
                          ease: Callable[[float], float] = ease_out_quart,
                          on_done: Optional[Callable[[], None]] = None) -> None:
        try:
            scale = self._win_scale()
            start_w, start_h = self._logical_size()
            start_x, start_y = self.winfo_x() / scale, self.winfo_y() / scale
        except tk.TclError:
            return
        target_x = start_x if x is None else x
        target_y = start_y if y is None else y

        if self._geom_tween is not None:
            self._geom_tween.cancel()
            self._geom_tween = None

        def frame(t: float) -> None:
            try:
                cw = max(MIN_WINDOW_WIDTH, lerp(start_w, width, t))
                ch = max(COLLAPSED_HEIGHT, lerp(start_h, height, t))
                cx = lerp(start_x, target_x, t)
                cy = lerp(start_y, target_y, t)
                tk.Tk.geometry(
                    self,
                    f"{round(cw * scale)}x{round(ch * scale)}+{round(cx * scale)}+{round(cy * scale)}",
                )
            except tk.TclError:
                pass

        def done() -> None:
            self._geom_tween = None
            try:
                self.geometry(f"{width}x{height}+{round(target_x)}+{round(target_y)}")
            except tk.TclError:
                pass
            if on_done is not None:
                try:
                    on_done()
                except tk.TclError:
                    pass

        self._geom_tween = Tween(self, duration, frame, done, ease=ease)

    def _intro(self) -> None:
        try:
            self.update_idletasks()
            scale = self._win_scale()
            px = self.winfo_x()
            py = self.winfo_y()
        except tk.TclError:
            return
        self._alpha = 0.0
        self._set_alpha(0.0)
        self._fade_alpha(self._opacity, 240)

        self._glow_color = COLORS["accent"]
        for edge in self._edges:
            edge.configure(bg=COLORS["accent"])
        self.after(220, lambda: self._animate_glow(
            COLORS["accent"] if self.focus_get() is not None else self._resting_glow(), 300
        ))

        offset = round(16 * scale)

        def frame(t: float) -> None:
            try:
                tk.Tk.geometry(self, f"+{px}+{round(py + (1.0 - t) * offset)}")
            except tk.TclError:
                pass

        Tween(self, 260, frame, ease=ease_out_quart)

    # ---------------------------------------------- drag + magnetic snap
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

        if not (event.state & 0x20000):
            w, h = self.winfo_width(), self.winfo_height()
            ml, mt, mr, mb = get_monitor_work_area(self, int(x + w / 2), int(y + h / 2))
            if abs(x - ml) <= SNAP_THRESHOLD:
                x = ml + 4
            elif abs((x + w) - mr) <= SNAP_THRESHOLD:
                x = mr - w - 4
            if abs(y - mt) <= SNAP_THRESHOLD:
                y = mt + 4
            elif abs((y + h) - mb) <= SNAP_THRESHOLD:
                y = mb - h - 4

        scale = self._win_scale()
        self.geometry(f"+{round(x / scale)}+{round(y / scale)}")

    def _end_drag(self, _event: tk.Event) -> None:
        if self._drag_offset is None:
            return
        self._drag_offset = None
        scale = self._win_scale()
        self.store.settings["pos"] = [round(self.winfo_x() / scale), round(self.winfo_y() / scale)]
        self.store.touch()

    # ----------------------------------------------------------------- tabs
    def _select_tab(self, key: str, persist: bool = True, animate: bool = True) -> None:
        self._tab = key if key in ("notes", "tasks") else "notes"
        if self._tab == "notes":
            self._tasks_view.grid_remove()
            self._notes_view.grid()
        else:
            self._notes_view.grid_remove()
            self._tasks_view.grid()

        self._tabs.set_active(self._tab, animate=animate)
        self._update_hairline_progress(animate=animate)
        if self._search_open:
            self._on_search_query(self._search_bar.query(), 0)

        if persist:
            self.store.settings["tab"] = self._tab
            self.store.touch()

    def _update_hairline_progress(self, animate: bool = True) -> None:
        if self._tab != "tasks":
            if self._progress_tween is not None:
                self._progress_tween.cancel()
                self._progress_tween = None
            self._progress_fill.place_forget()
            return

        done, total = self.store.counts()
        target = (done / total) if total > 0 else 0.0
        start = self._progress_ratio
        if not animate or abs(target - start) < 0.005:
            self._progress_ratio = target
            if target > 0:
                self._progress_fill.place(relx=0, rely=0, relwidth=target, relheight=1.0)
            else:
                self._progress_fill.place_forget()
            return

        if self._progress_tween is not None:
            self._progress_tween.cancel()

        def frame(t: float) -> None:
            val = clamp(lerp(start, target, t), 0.0, 1.0)
            self._progress_ratio = val
            if val > 0.004:
                self._progress_fill.place(relx=0, rely=0, relwidth=val, relheight=1.0)
            else:
                self._progress_fill.place_forget()

        def done_cb() -> None:
            self._progress_tween = None
            self._progress_ratio = target

        self._progress_tween = Tween(self, 260, frame, done_cb, ease=ease_out_cubic)

    # ---------------------------------------------------------- multi-notes
    def _rebuild_note_chips(self) -> None:
        for child in self._note_chips_frame.winfo_children():
            child.destroy()
        self._note_rename_entry = None

        pages = self.store.note_pages
        active_id = self.store.active_note["id"]
        can_delete = len(pages) > 1

        # Cap visible chips based on current window width so the '+' button never clips off-screen
        lw, _lh = self._logical_size()
        max_chips = 2 if lw < 345 else (3 if lw < 410 else 5)
        if len(pages) <= max_chips:
            visible_pages = pages
            hidden_count = 0
        else:
            active_idx = next((i for i, p in enumerate(pages) if p["id"] == active_id), 0)
            start = max(0, min(active_idx - (max_chips // 2), len(pages) - max_chips))
            visible_pages = pages[start:start + max_chips]
            hidden_count = len(pages) - len(visible_pages)

        for page in visible_pages:
            pid = page["id"]
            is_active = pid == active_id
            chip = ctk.CTkFrame(
                self._note_chips_frame,
                fg_color=COLORS["surface"] if is_active else "transparent",
                corner_radius=7,
                height=24,
            )
            chip.pack(side="left", padx=(0, 4))

            display_title = page["title"]
            if len(visible_pages) >= 3 and len(display_title) > 9:
                display_title = display_title[:8] + "…"

            title_lbl = ctk.CTkLabel(
                chip,
                text=display_title,
                text_color=COLORS["text"] if is_active else COLORS["text_faint"],
                font=ctk.CTkFont(
                    family=FONT_FAMILY, size=11, weight="bold" if is_active else "normal"
                ),
                cursor="hand2",
                padx=7,
            )
            title_lbl.pack(side="left", pady=1)
            attach_tooltip(title_lbl, f"{page['title']} (double-click to rename)")
            title_lbl.bind("<Button-1>", lambda _e, nid=pid: self.switch_note(nid))
            title_lbl.bind(
                "<Double-Button-1>",
                lambda _e, nid=pid, c=chip, l=title_lbl: self._start_note_rename(nid, c, l),
            )

            if is_active:
                if can_delete:
                    close_lbl = ctk.CTkLabel(
                        chip,
                        text="×",
                        text_color=COLORS["text_faint"],
                        font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                        cursor="hand2",
                        padx=4,
                    )
                    close_lbl.pack(side="left", pady=1)
                    close_lbl.bind("<Button-1>", lambda _e, nid=pid: self.delete_note_page(nid))
                bar = ctk.CTkFrame(chip, fg_color=COLORS["accent"], height=2, corner_radius=1)
                bar.place(relx=0.15, rely=1.0, y=-2, relwidth=0.70, anchor="sw")

        if hidden_count > 0:
            more_btn = ctk.CTkButton(
                self._note_chips_frame,
                text=f"+{hidden_count}",
                width=26,
                height=22,
                corner_radius=6,
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_MONO, size=10, weight="bold"),
                command=self.toggle_palette,
            )
            more_btn.pack(side="left", padx=(0, 2))
            attach_tooltip(more_btn, f"{hidden_count} more notes (Ctrl+K to jump)")

    def switch_note(self, note_id: str) -> None:
        if note_id == self.store.active_note["id"]:
            return
        self.store.notes = self._editor.get("1.0", "end-1c")
        if self.store.select_note(note_id) is None:
            return
        self._load_active_note_into_editor()
        self._rebuild_note_chips()

    def _load_active_note_into_editor(self) -> None:
        self._md.clear_ink()
        self._editor.delete("1.0", "end")
        self._editor.insert("1.0", self.store.notes)
        self._md.highlight()
        self._update_placeholder()
        self._refresh_notes_status()
        if self._search_open and self._tab == "notes":
            self._on_search_query(self._search_bar.query(), 0)

    def create_new_note(self) -> None:
        if self._tab != "notes":
            self._select_tab("notes")
        self.store.notes = self._editor.get("1.0", "end-1c")
        page = self.store.add_note()
        self._load_active_note_into_editor()
        self._rebuild_note_chips()
        self._editor.focus_set()
        self._toast.show(f"Created {page['title']}", ms=1200)

    def delete_note_page(self, note_id: str) -> None:
        if len(self.store.note_pages) <= 1:
            self._toast.show("Keep at least one note")
            return
        if self.store.delete_note(note_id):
            self._load_active_note_into_editor()
            self._rebuild_note_chips()
            self._toast.show("Note removed", ms=1200)

    def _start_note_rename(self, note_id: str, chip: ctk.CTkFrame, label: ctk.CTkLabel) -> None:
        if self._note_rename_entry is not None:
            return
        if note_id != self.store.active_note["id"]:
            self.switch_note(note_id)
            return
        current = self.store.active_note["title"]
        label.pack_forget()
        entry = ctk.CTkEntry(
            chip,
            width=max(64, len(current) * 7 + 16),
            height=20,
            corner_radius=5,
            border_width=1,
            border_color=COLORS["accent"],
            fg_color=COLORS["bg"],
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        entry.insert(0, current)
        entry.pack(side="left", padx=2, pady=1)
        entry.focus_set()
        entry.select_range(0, "end")
        entry.bind("<Return>", lambda _e: self._commit_note_rename(note_id))
        entry.bind("<Escape>", lambda _e: self._cancel_note_rename())
        entry.bind("<FocusOut>", lambda _e: self._commit_note_rename(note_id))
        self._note_rename_entry = entry

    def _cancel_note_rename(self) -> str:
        self._note_rename_entry = None
        self._rebuild_note_chips()
        self._editor.focus_set()
        return "break"

    def _commit_note_rename(self, note_id: str) -> str:
        if self._note_rename_entry is None:
            return "break"
        entry = self._note_rename_entry
        self._note_rename_entry = None
        new_title = entry.get().strip()
        if new_title:
            self.store.rename_note(note_id, new_title)
        self._rebuild_note_chips()
        self._editor.focus_set()
        return "break"

    # --------------------------------------------------------------- sizes
    def cycle_size(self) -> None:
        self._custom_size = None
        self.store.settings["custom_size"] = None
        index = (SIZE_ORDER.index(self._size_key) + 1) % len(SIZE_ORDER)
        self.set_size(SIZE_ORDER[index])

    def set_size(self, key: str, animate: bool = True, announce: bool = True) -> None:
        if key not in SIZES:
            key = DEFAULT_SIZE
        self._custom_size = None
        self.store.settings["custom_size"] = None
        label, width, height = SIZES[key]
        cur_w, cur_h = self._logical_size()
        changed = key != self._size_key or cur_w != width or cur_h != height
        self._size_key = key
        self.store.settings["size"] = key
        self.store.touch()
        if announce:
            self._toast.show(f"Size: {label}", ms=1300)
        if self._collapsed or not changed:
            return

        scale = self._win_scale()
        lx, ly = self.winfo_x() / scale, self.winfo_y() / scale

        if not animate:
            x, y = self._clamp_to_screen(lx, ly, width, height)
            self.geometry(f"{width}x{height}+{round(x)}+{round(y)}")
            self._refresh_task_layout()
            self._rebuild_note_chips()
            return

        centre_x = lx + cur_w / 2.0
        centre_y = ly + cur_h / 2.0
        x, y = self._clamp_to_screen(centre_x - width / 2.0, centre_y - height / 2.0, width, height)

        def after_morph() -> None:
            self._refresh_task_layout()
            self._rebuild_note_chips()

        self._animate_geometry(width, height, x, y, 220, ease=ease_out_quart, on_done=after_morph)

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
        if self._collapsed:
            return
        if self._theme_studio.is_open:
            self._theme_studio.hide()
        if self._palette.is_open:
            self._palette.hide()
        self._collapsed = True
        self._minimize_button.set_icon("expand")
        self._body.grid_remove()
        self._hairline_wrap.grid_remove()
        self._grip.place_forget()
        self._update_collapsed_badge()
        self._collapsed_badge.grid(row=0, column=1, sticky="ew", padx=6)
        lw, _lh = self._logical_size()
        self._animate_geometry(lw, self._collapsed_logical_height(), duration=180, ease=ease_out_quart)

    def expand_window(self) -> None:
        if not self._collapsed:
            return
        self._collapsed = False
        self._minimize_button.set_icon("minimize")
        self._collapsed_badge.grid_remove()
        width, height = self._current_target_size()

        def reveal_body() -> None:
            if self._collapsed:
                return
            self._hairline_wrap.grid()
            self._body.grid()
            self._grip.place(relx=1.0, rely=1.0, x=-3, y=-3, anchor="se")
            tk.Misc.lift(self._grip)
            self._refresh_task_layout()

        self._animate_geometry(
            width, height, duration=190, ease=ease_out_quart, on_done=reveal_body
        )

    def _update_collapsed_badge(self) -> None:
        if self._tab == "notes":
            title = self.store.active_note["title"]
            words = len(self.store.notes.split())
            self._collapsed_badge.configure(text=f"{title} · {words}w")
        else:
            done, total = self.store.counts()
            self._collapsed_badge.configure(text=f"{done}/{total} tasks")

    # --------------------------------------------------------- themes & font
    def toggle_theme_studio(self) -> None:
        if self._collapsed:
            self.expand_window()
        if self._palette.is_open:
            self._palette.hide()
        if self._theme_studio.is_open:
            self._theme_studio.hide()
        else:
            self._theme_studio.show()

    def _studio_state(self) -> Dict[str, object]:
        return {
            "theme": self.theme_key,
            "opacity": self._opacity,
            "font_size": self._font_size,
            "mono_mode": self._mono_mode,
            "markdown_hl": self._markdown_hl,
            "ghost_mode": self.ghost_mode,
            "auto_shade": self._auto_shade,
        }

    def set_theme(self, key: str) -> None:
        old_mode = theme_mode(self.theme_key)
        old_colors = dict(COLORS)
        resolved = apply_theme(key)
        new_colors = dict(COLORS)
        self.theme_key = resolved
        new_mode = theme_mode(resolved)

        self.store.settings["theme"] = resolved
        self.store.touch()

        if self._theme_tween is not None:
            self._theme_tween.cancel()
            self._theme_tween = None
        if self._glow_tween is not None:
            self._glow_tween.cancel()
            self._glow_tween = None

        if self._tray is not None:
            self._tray.refresh_icon()
        self._toast.show(f"Theme: {theme_label(resolved)}", ms=1300)

        # If all colors are identical, nothing to animate
        if old_colors == new_colors:
            self._refresh_all_themes()
            return

        mid_applied = {"done": False}
        base_alpha = self._opacity
        focused = self.focus_get() is not None

        def apply_mid_controls() -> None:
            if new_mode != old_mode:
                ctk.set_appearance_mode(new_mode)
            apply_immersive_dark_mode(self, new_mode == "dark")
            self._refresh_all_themes(animate_glow=False)

        def frame(t: float) -> None:
            # Smoothly interpolate key visible surfaces at 60fps
            bg = mix(old_colors["bg"], new_colors["bg"], t)
            card = mix(old_colors["surface_card"], new_colors["surface_card"], t)
            surf = mix(old_colors["surface"], new_colors["surface"], t)
            surf_h = mix(old_colors["surface_hover"], new_colors["surface_hover"], t)
            acc = mix(old_colors["accent"], new_colors["accent"], t)
            acc_soft = mix(old_colors["accent_soft"], new_colors["accent_soft"], t)
            txt = mix(old_colors["text"], new_colors["text"], t)
            txt_f = mix(old_colors["text_faint"], new_colors["text_faint"], t)
            border = mix(old_colors["border"], new_colors["border"], t)

            # Subtle 10% glass breath (never darkens/flashes, just melts smoothly)
            breath = base_alpha * (1.0 - 0.10 * math.sin(math.pi * min(1.0, t)))
            self._set_alpha(breath)

            # Temporarily set blended palette only for _tabs/_theme_button paint, then restore new_colors
            COLORS.update({
                "bg": bg, "surface": surf, "surface_card": card,
                "surface_hover": surf_h, "accent": acc, "accent_soft": acc_soft,
                "text": txt, "text_faint": txt_f, "border": border,
            })

            try:
                tk.Tk.configure(self, bg=bg)
                for f in (
                    self._header, self._controls, self._body,
                    self._notes_view, self._tasks_view, self._note_bar,
                    self._note_chips_frame, self._filter_bar,
                    self._notes_footer, self._status_wrap,
                    self._tasks_entry_row, self._tasks_footer,
                ):
                    f.configure(fg_color=bg)
                inner = getattr(self._editor, "_textbox", None)
                if inner is not None:
                    inner.configure(bg=card, fg=txt, insertbackground=txt)
                self._tabs.refresh_theme()
                self._theme_button.refresh_theme(bg=bg, fg=acc, active_fg=acc)
                self._hairline_wrap.configure(fg_color=border)
                self._progress_fill.configure(fg_color=acc)
                self._collapsed_badge.configure(bg=bg, fg=txt_f)

                target_edge = acc if focused else (acc_soft if self.pinned else border)
                self._glow_color = target_edge
                for edge in self._edges:
                    edge.configure(bg=target_edge)
            except tk.TclError:
                pass
            finally:
                COLORS.update(new_colors)

            if not mid_applied["done"] and t >= 0.45:
                mid_applied["done"] = True
                apply_mid_controls()

        def done() -> None:
            self._theme_tween = None
            COLORS.update(new_colors)
            self._set_alpha(base_alpha)
            if not mid_applied["done"]:
                apply_mid_controls()
            else:
                self._refresh_all_themes(animate_glow=False)

        self._theme_tween = Tween(self, 280, frame, done, ease=ease_out_quart)

    def _refresh_all_themes(self, animate_glow: bool = True) -> None:
        self.configure(fg_color=COLORS["bg"])
        for frame in (
            self._header, self._controls, self._body,
            self._notes_view, self._tasks_view, self._note_bar,
            self._note_chips_frame, self._filter_bar,
            self._notes_footer, self._status_wrap,
            self._tasks_entry_row, self._tasks_footer,
        ):
            frame.configure(fg_color=COLORS["bg"])

        self._tabs.refresh_theme()

        self._theme_button.refresh_theme(
            bg=COLORS["bg"], fg=COLORS["accent"], active_fg=COLORS["accent"]
        )
        for btn in (
            self._palette_button, self._pin_button, self._size_button,
            self._minimize_button, self._close_button, self._add_note_btn,
            self._search_btn_notes, self._task_add_btn, self._search_btn_tasks,
        ):
            btn.refresh_theme(bg=COLORS["bg"])

        self._hairline_wrap.configure(fg_color=COLORS["border"])
        self._progress_fill.configure(fg_color=COLORS["accent"])
        self._collapsed_badge.configure(bg=COLORS["bg"], fg=COLORS["text_faint"])

        card_bg = COLORS.get("surface_card", COLORS["bg"])
        self._editor_border_color = COLORS["border"]
        self._editor.configure(
            fg_color=card_bg,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            scrollbar_button_color=COLORS["surface"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        self._placeholder.configure(fg_color=card_bg, text_color=COLORS["text_faint"])
        self._md.configure_style(self._font_size, self._mono_mode, self._markdown_hl)
        self._md.highlight()

        self._task_entry.configure(
            fg_color=card_bg,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_faint"],
        )
        self._task_list.refresh_theme(font_size=self._font_size)
        self._refresh_filter_buttons()

        for pill in (self._opacity_pill_notes, self._opacity_pill_tasks):
            pill.configure(
                bg_color=COLORS["bg"],
                hover_color=COLORS["surface"],
                text_color=COLORS["text_faint"],
            )
        for btn in (self._copy_button, self._task_copy_button):
            btn.configure(
                bg_color=COLORS["bg"],
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text_muted"],
            )
        self._clear_button.refresh_theme()
        self._clear_done_button.refresh_theme()
        self._task_status.configure(text_color=COLORS["text_faint"])

        self._search_bar.refresh_theme()
        self._palette.refresh_theme()
        if self._theme_studio.is_open:
            self._theme_studio.refresh()
        self._toast.refresh_theme()
        self._rebuild_note_chips()
        self._paint_grip()
        self._refresh_notes_status()
        self._refresh_task_status()

        target_glow = COLORS["accent"] if self.focus_get() is not None else self._resting_glow()
        apply_immersive_dark_mode(self, theme_mode(self.theme_key) == "dark")
        if animate_glow:
            self._animate_glow(target_glow, duration=320)
        else:
            self._glow_color = target_glow
            for edge in self._edges:
                edge.configure(bg=target_glow)
            apply_dwm_border_color(self, target_glow)

    def step_font_size(self, delta: int) -> None:
        self.set_font_size(self._font_size + delta)

    def set_font_size(self, size: int) -> None:
        size = int(_clamp(size, MIN_FONT_SIZE, MAX_FONT_SIZE))
        if size == self._font_size:
            return
        self._font_size = size
        self.store.settings["font_size"] = size
        self.store.touch()
        self._md.configure_style(self._font_size, self._mono_mode, self._markdown_hl)
        self._md.highlight()
        self._placeholder.configure(font=ctk.CTkFont(family=FONT_FAMILY, size=self._font_size))
        self._task_list.refresh_theme(font_size=self._font_size)
        self._toast.show(f"Font size: {size}px", ms=1100)

    def toggle_mono_mode(self) -> None:
        self._mono_mode = not self._mono_mode
        self.store.settings["mono_mode"] = self._mono_mode
        self.store.touch()
        self._md.configure_style(self._font_size, self._mono_mode, self._markdown_hl)
        self._md.highlight()
        self._toast.show("Monospace font" if self._mono_mode else "UI Sans font", ms=1200)

    def toggle_markdown_hl(self) -> None:
        self._markdown_hl = not self._markdown_hl
        self.store.settings["markdown_hl"] = self._markdown_hl
        self.store.touch()
        self._md.configure_style(self._font_size, self._mono_mode, self._markdown_hl)
        self._md.highlight()
        self._toast.show("Markdown styling ON" if self._markdown_hl else "Plain text mode", ms=1200)

    def toggle_auto_shade(self) -> None:
        self._auto_shade = not self._auto_shade
        self.store.settings["auto_shade"] = self._auto_shade
        self.store.touch()
        self._toast.show("Auto-shade on unfocus ON" if self._auto_shade else "Auto-shade OFF", ms=1300)

    # ------------------------------------------------------------ ghost mode
    def toggle_ghost_mode(self) -> None:
        self.ghost_mode = not self.ghost_mode
        ok = set_click_through(self, self.ghost_mode)
        if not ok:
            self.ghost_mode = False
            self._toast.show("Ghost mode is Windows-only")
            return
        if self.ghost_mode:
            if not self.pinned:
                self.pinned = True
                self._apply_pin()
            self._fade_alpha(min(self._opacity, 0.72), 180)
            self._toast.show("Ghost mode ON (Ctrl+Shift+G to exit)", ms=2400)
        else:
            self._fade_alpha(self._opacity, 180)
            self._toast.show("Ghost mode OFF", ms=1300)
        self._refresh_notes_status()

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
        pct = f"{round(self._opacity * 100)}%"
        for pill in (self._opacity_pill_notes, self._opacity_pill_tasks):
            pill.configure(text=pct)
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

    # -------------------------------------------------------- search & find
    def open_search(self) -> None:
        if self._collapsed:
            self.expand_window()
        if not self._search_open:
            self._search_open = True
            self._search_bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 0))
        self._search_bar.open()

    def close_search(self) -> None:
        if not self._search_open:
            return
        self._search_open = False
        self._search_bar.grid_remove()
        self._md.highlight_search("", 0)
        self._task_list.set_search("")
        self._focus_active_input()

    def _on_search_query(self, query: str, index: int) -> None:
        if self._tab == "notes":
            total, _pos = self._md.highlight_search(query, index)
            self._search_bar.set_match_count(total, index)
        else:
            count = self._task_list.set_search(query)
            self._search_bar.set_match_count(count, 0)

    # ------------------------------------------------------- command palette
    def toggle_palette(self) -> None:
        if self._collapsed:
            self.expand_window()
        if self._theme_studio.is_open:
            self._theme_studio.hide()
        if self._palette.is_open:
            self._palette.hide()
        else:
            self._palette.show()

    def open_palette_from_tray(self) -> None:
        self.show_window()
        self.after(60, self._palette.show)

    def _focus_active_input(self) -> None:
        if self._tab == "notes":
            self._editor.focus_set()
        else:
            self._task_entry.focus_set()

    def _build_commands(self) -> List[CommandItem]:
        cmds: List[CommandItem] = [
            ("THEME", "Themes & Appearance", "Ctrl+T", self.toggle_theme_studio),
            ("NOTE", "New note page", "Ctrl+N", self.create_new_note),
            ("EDIT", "Find in current view", "Ctrl+F", self.open_search),
            ("EDIT", "Insert timestamp", "Ctrl+Shift+D", self.insert_timestamp),
            ("EDIT", "Toggle line checkbox", "Ctrl+Enter", self._toggle_md_checkbox),
            ("COPY", "Export all as Markdown", "", self.copy_export_markdown),
            ("VIEW", f"Switch to {'Tasks' if self._tab == 'notes' else 'Notes'}", "Ctrl+Tab", self._cycle_tab),
            ("VIEW", "Toggle monospace font", "", self.toggle_mono_mode),
            ("VIEW", "Toggle Markdown style", "", self.toggle_markdown_hl),
            ("VIEW", "Zoom in font", "Ctrl+=", lambda: self.step_font_size(1)),
            ("VIEW", "Zoom out font", "Ctrl+-", lambda: self.step_font_size(-1)),
            ("WIN", f"{'Unpin' if self.pinned else 'Pin'} always on top", "Ctrl+Shift+P", self.toggle_pin),
            ("WIN", f"{'Exit' if self.ghost_mode else 'Enable'} Ghost click-through", "Ctrl+Shift+G", self.toggle_ghost_mode),
            ("WIN", f"{'Disable' if self._auto_shade else 'Enable'} auto-shade", "", self.toggle_auto_shade),
            ("WIN", "Cycle size preset", "", self.cycle_size),
            ("FILE", "Open data folder", "", lambda: open_folder(data_dir())),
        ]
        for page in self.store.note_pages:
            pid = page["id"]
            if pid != self.store.active_note["id"]:
                cmds.append(("JUMP", f"Open: {page['title']}", "", lambda n=pid: self._jump_to_note(n)))
        for tkey in theme_keys():
            marker = " *" if tkey == self.theme_key else ""
            cmds.append(("THEME", f"Theme: {theme_label(tkey)}{marker}", "", lambda k=tkey: self.set_theme(k)))
        return cmds

    def _jump_to_note(self, note_id: str) -> None:
        if self._tab != "notes":
            self._select_tab("notes")
        self.switch_note(note_id)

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
            self._placeholder.place(x=18, y=12)
            self._placeholder.lift()
        except Exception:
            pass

    def _on_editor_return(self) -> Optional[str]:
        res = self._md.on_return()
        if res == "break":
            self._on_notes_changed()
        return res

    def _wrap_md(self, delim: str) -> str:
        self._md.wrap_selection(delim)
        self._on_notes_changed()
        return "break"

    def _toggle_md_checkbox(self) -> str:
        if self._tab != "notes":
            self._select_tab("notes")
        self._md.toggle_checkbox()
        self._on_notes_changed()
        return "break"

    def insert_timestamp(self) -> None:
        if self._tab != "notes":
            self._select_tab("notes")
        stamp = time.strftime("%Y-%m-%d %H:%M")
        self._editor.insert("insert", stamp)
        self._on_notes_changed()

    def _on_notes_changed(self, _event=None) -> None:
        text = self._editor.get("1.0", "end-1c")
        if text != self.store.notes:
            self.store.notes = text
            self._status_dot.configure(text_color=COLORS["warning"])
            self._set_notes_status("Saving…")
            self._pulse_typing_border()
        self._update_placeholder()
        self._schedule_md_highlight()

    def _pulse_typing_border(self) -> None:
        target = mix(COLORS["border"], COLORS["accent"], 0.40)
        if self._editor_border_color != target:
            self._animate_editor_border(target, 110)
        if self._type_glow_job is not None:
            try:
                self.after_cancel(self._type_glow_job)
            except Exception:
                pass
        self._type_glow_job = self.after(
            520, lambda: self._animate_editor_border(COLORS["border"], 260)
        )

    def _animate_editor_border(self, target: str, duration: int) -> None:
        start = self._editor_border_color
        if start == target:
            return
        if self._type_glow_tween is not None:
            self._type_glow_tween.cancel()

        def frame(t: float) -> None:
            col = mix(start, target, t)
            self._editor_border_color = col
            try:
                self._editor.configure(border_color=col)
            except tk.TclError:
                pass

        self._type_glow_tween = Tween(self, duration, frame, ease=ease_out_quart)

    def _schedule_md_highlight(self) -> None:
        if self._md_job is not None:
            try:
                self.after_cancel(self._md_job)
            except Exception:
                pass
        self._md_job = self.after(90, self._run_md_highlight)

    def _run_md_highlight(self) -> None:
        self._md_job = None
        self._md.highlight()
        if self._search_open and self._tab == "notes":
            self._on_search_query(self._search_bar.query(), 0)

    def _set_notes_status(self, text: str, warn: bool = False) -> None:
        self._notes_status.configure(
            text=text,
            text_color=COLORS["danger"] if warn else COLORS["text_faint"],
        )

    def _refresh_notes_status(self) -> None:
        text = self.store.notes
        words = len(text.split())
        chars = len(text)
        when = ""
        if self.store.last_saved:
            when = " · " + time.strftime("%H:%M", time.localtime(self.store.last_saved))
        ghost = " · GHOST" if self.ghost_mode else ""
        warn = self.store.last_error is not None
        self._status_dot.configure(
            text_color=COLORS["danger"] if warn else COLORS["success"]
        )
        self._set_notes_status(f"{words}w · {chars}c{when}{ghost}", warn=warn)

    # ----------------------------------------------------------------- tasks
    def _set_task_filter(self, mode: str) -> None:
        self._task_list.set_filter(mode)
        self._refresh_filter_buttons()

    def _refresh_filter_buttons(self) -> None:
        active_mode = self.store.settings.get("task_filter", "all")
        for key, btn in self._filter_buttons.items():
            is_act = key == active_mode
            btn.configure(
                fg_color=COLORS["surface"] if is_act else "transparent",
                hover_color=COLORS["surface_hover"],
                text_color=COLORS["text"] if is_act else COLORS["text_faint"],
            )

    def _on_task_add(self, _event=None):
        text = self._task_entry.get()
        if self._task_list.add(text):
            self._task_entry.delete(0, "end")
        self._task_entry.focus_set()
        return "break"

    def _refresh_task_status(self) -> None:
        done, total = self.store.counts()
        if total == 0:
            self._task_status.configure(text="No tasks yet")
        elif done == total:
            self._task_status.configure(text=f"All {total} done!")
            if self._last_task_done != done and total > 0:
                self._pulse_celebration_glow()
        else:
            pct = round(done * 100 / total)
            self._task_status.configure(text=f"{done}/{total} done ({pct}%)")
        self._last_task_done = done
        self._update_hairline_progress(animate=True)

    # ------------------------------------------------------------------ copy
    def copy_current(self) -> None:
        if self._tab == "notes":
            text = self._editor.get("1.0", "end-1c")
        else:
            text = "\n".join(
                f"[{'x' if task.get('done') else ' '}] {task.get('text', '')}"
                for task in self.store.tasks
            )
        self._copy_text(text, "Copied!")

    def copy_export_markdown(self) -> None:
        self.store.notes = self._editor.get("1.0", "end-1c")
        md = self.store.export_markdown(include_all_notes=True)
        self._copy_text(md, "Exported Markdown!")

    def _copy_text(self, text: str, toast_msg: str) -> None:
        if not text.strip():
            self._toast.show("Nothing to copy")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
        except tk.TclError:
            self._toast.show("Clipboard unavailable")
            return
        self._toast.show(toast_msg, ms=1300)

    # ----------------------------------------------------------------- clear
    def clear_notes(self) -> None:
        self._md.clear_ink()
        self._editor.delete("1.0", "end")
        self.store.notes = ""
        self._md.highlight()
        self._update_placeholder()
        self._refresh_notes_status()
        self._toast.show("Note cleared")

    def clear_completed(self) -> None:
        removed = self._task_list.clear_completed()
        self._toast.show(f"{removed} cleared" if removed else "Nothing completed yet")

    # ------------------------------------------------------------ auto-save
    def _on_state_saved(self, ok: bool, error: Optional[str]) -> None:
        self.post(self._after_state_saved, ok, error)

    def _after_state_saved(self, ok: bool, error: Optional[str]) -> None:
        if ok:
            self._refresh_notes_status()
        else:
            self._status_dot.configure(text_color=COLORS["danger"])
            self._set_notes_status("Not saved", warn=True)
            if error:
                print(f"Auto-save failed: {error}")

    def _periodic_flush(self) -> None:
        self.store.flush()
        self.after(30000, self._periodic_flush)

    def _persist_all(self) -> None:
        settings = self.store.settings
        settings["pinned"] = bool(self.pinned)
        settings["opacity"] = round(self._opacity, 3)
        settings["tab"] = self._tab
        settings["size"] = self._size_key
        settings["custom_size"] = list(self._custom_size) if self._custom_size else None
        settings["theme"] = self.theme_key
        settings["font_size"] = self._font_size
        settings["mono_mode"] = self._mono_mode
        settings["markdown_hl"] = self._markdown_hl
        settings["auto_shade"] = self._auto_shade
        try:
            scale = self._win_scale()
            settings["pos"] = [round(self.winfo_x() / scale), round(self.winfo_y() / scale)]
        except tk.TclError:
            pass
        try:
            self.store.notes = self._editor.get("1.0", "end-1c")
        except tk.TclError:
            pass
        self.store.flush()

    # ---------------------------------------------------------- show / hide
    def toggle_visibility(self) -> None:
        if self.ghost_mode:
            self.toggle_ghost_mode()
            return
        if self.winfo_ismapped():
            self.hide_to_tray()
        else:
            self.show_window()

    def show_window(self) -> None:
        was_hidden = not self.winfo_ismapped()
        self.deiconify()
        self._apply_pin()
        if was_hidden:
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
        self._focus_active_input()

    def hide_to_tray(self) -> None:
        if self._theme_studio.is_open:
            self._theme_studio.hide()
        if self._palette.is_open:
            self._palette.hide()
        self._persist_all()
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
        if self.ghost_mode:
            set_click_through(self, False)
        self._md.clear_ink()
        self._persist_all()
        for tween in (
            self._geom_tween,
            self._alpha_tween,
            self._glow_tween,
            self._theme_tween,
            self._progress_tween,
            self._type_glow_tween,
        ):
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

        self._hotkey = HotkeyManager(
            lambda: self.post(self.toggle_visibility),
            HOTKEY,
            extra_hotkeys={"ctrl+shift+g": lambda: self.post(self.toggle_ghost_mode)},
        )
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
