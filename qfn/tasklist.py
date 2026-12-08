"""The Tasks tab: fast capture plus a clickable daily checklist."""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Dict, Optional

import customtkinter as ctk

from .anim import Tween, ease_out_cubic, mix
from .config import COLORS, FONT_FAMILY
from .storage import Store
from .widgets import IconButton


_FONTS = {}


def _task_font(done: bool) -> ctk.CTkFont:
    """Completed tasks are struck through *and* dimmed, so the state reads at a glance."""
    if done not in _FONTS:
        _FONTS[done] = ctk.CTkFont(family=FONT_FAMILY, size=13, overstrike=done)
    return _FONTS[done]


class TaskRow(ctk.CTkFrame):
    """One checklist line: checkbox, wrapped text, delete button.

    Rows fade in when the list is rebuilt, and the label colour slides between
    "active" and "done" instead of flipping, so completing a task feels soft.
    """

    FADE_MS = 220

    def __init__(
        self,
        master: tk.Misc,
        task: Dict[str, Any],
        store: Store,
        on_changed: Callable[[], None],
        on_deleted: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=COLORS["bg"], corner_radius=0)
        self.task = task
        self.store = store
        self._on_changed = on_changed
        self._on_deleted = on_deleted
        self._colour_tween: Optional[Tween] = None
        self.grid_columnconfigure(1, weight=1)

        done = bool(task.get("done"))
        wrap = int(getattr(master, "_wrap", 228))
        self._target_color = COLORS["text_faint"] if done else COLORS["text"]
        self._color = COLORS["bg"]  # start invisible-ish, then fade in

        self.var = tk.BooleanVar(value=done)
        self.checkbox = ctk.CTkCheckBox(
            self,
            text="",
            variable=self.var,
            width=18,
            height=18,
            checkbox_width=16,
            checkbox_height=16,
            corner_radius=5,
            border_width=2,
            border_color=COLORS["text_faint"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            checkmark_color="#FFFFFF",
            command=self._toggle,
        )
        self.checkbox.grid(row=0, column=0, sticky="n", padx=(4, 9), pady=(3, 0))

        self.label = ctk.CTkLabel(
            self,
            text=str(task.get("text", "")),
            anchor="w",
            justify="left",
            wraplength=wrap,
            font=_task_font(done),
            text_color=self._color,
        )
        self.label.grid(row=0, column=1, sticky="w", pady=1)

        self.delete_button = IconButton(
            self, "trash", self._delete, size=22, bg=COLORS["bg"],
            fg=COLORS["text_faint"],
        )
        self.delete_button.grid(row=0, column=2, sticky="ne", padx=(4, 2))

        # Fade the text in on the next tick, when the row is already laid out.
        self.after(10, lambda: self._animate_color(self._target_color, self.FADE_MS))

    # ------------------------------------------------------------- animation
    def set_wraplength(self, wrap: int) -> None:
        try:
            self.label.configure(wraplength=max(120, int(wrap)))
        except tk.TclError:
            pass

    def _animate_color(self, target: str, duration: int = 140) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        start = self._color
        self._target_color = target
        if self._colour_tween is not None:
            self._colour_tween.cancel()
            self._colour_tween = None
        if start == target:
            self.label.configure(text_color=target)
            return

        def frame(t: float) -> None:
            self._color = mix(start, target, t)
            try:
                self.label.configure(text_color=self._color)
            except tk.TclError:
                pass

        try:
            self._colour_tween = Tween(self, duration, frame, ease=ease_out_cubic)
        except tk.TclError:
            self._colour_tween = None

    def _toggle(self) -> None:
        done = bool(self.var.get())
        self.store.set_task_done(str(self.task.get("id")), done)
        self.task["done"] = done
        # Update in place instead of rebuilding the list: the checkbox that fired
        # this callback must not be destroyed while it is handling the event.
        self.label.configure(font=_task_font(done))
        self._animate_color(COLORS["text_faint"] if done else COLORS["text"])
        self._on_changed()

    def _delete(self) -> None:
        self.store.delete_task(str(self.task.get("id")))
        self._on_deleted()


class TaskList(ctk.CTkScrollableFrame):
    """Scrollable checklist bound to a :class:`Store`."""

    def __init__(self, master: tk.Misc, store: Store,
                 on_change: Optional[Callable[[], None]] = None,
                 wraplength: int = 228, **kwargs) -> None:
        super().__init__(
            master,
            fg_color=COLORS["bg"],
            corner_radius=0,
            scrollbar_button_color=COLORS["surface"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
            **kwargs,
        )
        self.store = store
        self._wrap = wraplength
        self._on_change = on_change or (lambda: None)
        self.rebuild()

    # ------------------------------------------------------------------ render
    def rebuild(self) -> None:
        for child in self.winfo_children():
            child.destroy()

        tasks = self.store.tasks
        if not tasks:
            hint = ctk.CTkLabel(
                self,
                text="No tasks yet.\nType above and press Enter.",
                text_color=COLORS["text_faint"],
                justify="left",
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            hint.pack(anchor="w", padx=8, pady=12)
        else:
            for task in tasks:
                row = TaskRow(self, task, self.store, self._row_changed, self._row_deleted)
                row.pack(fill="x", padx=2, pady=1)
        self._on_change()

    def set_wraplength(self, wrap: int) -> None:
        """Fit the task text to the current window width."""
        wrap = max(120, int(wrap))
        if wrap == self._wrap:
            return
        self._wrap = wrap
        for child in self.winfo_children():
            if isinstance(child, TaskRow):
                child.set_wraplength(wrap)

    def _row_changed(self) -> None:
        self._on_change()

    def _row_deleted(self) -> None:
        self._on_change()
        # Rebuild on the next idle tick: the delete button is mid-callback here.
        self.after(10, self.rebuild)

    # ----------------------------------------------------------------- actions
    def add(self, text: str) -> bool:
        """Add a task; returns True when something was actually added."""
        if self.store.add_task(text) is None:
            return False
        self.rebuild()
        return True

    def clear_completed(self) -> int:
        removed = self.store.clear_completed()
        if removed:
            self.rebuild()
        return removed
