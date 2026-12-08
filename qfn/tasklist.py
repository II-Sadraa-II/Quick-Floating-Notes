"""The Tasks tab: fast capture, elevated task cards, priorities, inline edit, and filters."""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk

from .anim import Tween, ease_out_cubic, mix
from .config import COLORS, FONT_FAMILY
from .storage import Store
from .widgets import IconButton

_FONTS: Dict[tuple, ctk.CTkFont] = {}


def _task_font(done: bool, size: int = 13) -> ctk.CTkFont:
    """Completed tasks are struck through *and* dimmed, so the state reads at a glance."""
    key = (bool(done), int(size))
    if key not in _FONTS:
        _FONTS[key] = ctk.CTkFont(family=FONT_FAMILY, size=size, overstrike=done)
    return _FONTS[key]


class TaskRow(ctk.CTkFrame):
    """One elevated checklist card: priority marker, checkbox, editable text, delete."""

    FADE_MS = 180

    def __init__(
        self,
        master: tk.Misc,
        task: Dict[str, Any],
        store: Store,
        on_changed: Callable[[], None],
        on_deleted: Callable[[], None],
        *,
        font_size: int = 13,
        animate_in: bool = True,
        highlight_new: bool = False,
    ) -> None:
        card_bg = COLORS.get("surface_card", COLORS["surface"])
        super().__init__(
            master,
            fg_color=card_bg,
            corner_radius=10,
            border_width=1,
            border_color=COLORS["accent"] if highlight_new else COLORS["border"],
        )
        self.task = task
        self.store = store
        self._on_changed = on_changed
        self._on_deleted = on_deleted
        self._font_size = font_size
        self._card_bg = card_bg
        self._hovered = False
        self._colour_tween: Optional[Tween] = None
        self._border_tween: Optional[Tween] = None
        self._edit_entry: Optional[ctk.CTkEntry] = None
        self.grid_columnconfigure(2, weight=1)

        done = bool(task.get("done"))
        priority = int(task.get("priority", 0)) > 0
        wrap = int(getattr(master, "_wrap", 210))
        self._target_color = COLORS["text_faint"] if done else COLORS["text"]
        self._color = card_bg if animate_in else self._target_color

        # Subtle left accent pill for high-priority tasks
        self._prio_bar = ctk.CTkFrame(
            self,
            width=3,
            height=18,
            corner_radius=2,
            fg_color=COLORS["warning"] if (priority and not done) else card_bg,
        )
        self._prio_bar.grid(row=0, column=0, sticky="ns", padx=(5, 2), pady=6)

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
        self.checkbox.grid(row=0, column=1, sticky="n", padx=(3, 8), pady=(8, 8))

        self.label = ctk.CTkLabel(
            self,
            text=str(task.get("text", "")),
            anchor="w",
            justify="left",
            wraplength=wrap,
            font=_task_font(done, self._font_size),
            text_color=self._color,
        )
        self.label.grid(row=0, column=2, sticky="ew", pady=(7, 7))
        self.label.bind("<Double-Button-1>", self._start_edit)

        self.star_button = IconButton(
            self,
            "star",
            self._toggle_priority,
            size=22,
            bg=card_bg,
            fg=COLORS["text_faint"],
            active_fg=COLORS.get("warning", COLORS["accent"]),
            active=priority,
            tooltip="Toggle priority",
        )
        self.star_button.grid(row=0, column=3, sticky="ne", padx=(4, 2), pady=(6, 0))

        self.delete_button = IconButton(
            self, "trash", self._delete, size=22, bg=card_bg,
            fg=COLORS["text_faint"], tooltip="Delete task",
        )
        self.delete_button.grid(row=0, column=4, sticky="ne", padx=(0, 6), pady=(6, 0))

        for w in (self, self._prio_bar, self.checkbox, self.label, self.star_button, self.delete_button):
            w.bind("<Enter>", self._on_pointer_enter, add="+")
            w.bind("<Leave>", self._on_pointer_leave, add="+")

        if animate_in:
            self.after(10, lambda: self._animate_color(self._target_color, self.FADE_MS))
        if highlight_new:
            self.after(40, self._pulse_new_border)

    def _pulse_new_border(self) -> None:
        start_c = COLORS["accent"]
        end_c = COLORS["border"]

        def frame(t: float) -> None:
            try:
                self.configure(border_color=mix(start_c, end_c, t))
            except tk.TclError:
                pass

        try:
            self._border_tween = Tween(self, 520, frame, ease=ease_out_cubic)
        except tk.TclError:
            pass

    def _on_pointer_enter(self, _event=None) -> None:
        if not self._hovered:
            self._set_hover(True)

    def _on_pointer_leave(self, _event=None) -> None:
        # Delay slightly and verify cursor actually left the card's bounding box
        # so moving across child widgets never flickers hover off.
        try:
            self.after(15, self._check_pointer_left)
        except tk.TclError:
            pass

    def _check_pointer_left(self) -> None:
        try:
            if not self.winfo_exists():
                return
            px, py = self.winfo_pointerxy()
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
            inside = (rx <= px < rx + self.winfo_width()) and (ry <= py < ry + self.winfo_height())
            if not inside and self._hovered:
                self._set_hover(False)
        except tk.TclError:
            pass

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        bg = COLORS["surface"] if hovered else COLORS.get("surface_card", COLORS["surface"])
        if bg == self._card_bg:
            return
        self._card_bg = bg
        try:
            self.configure(fg_color=bg)
            self.star_button.refresh_theme(bg=bg)
            self.delete_button.refresh_theme(bg=bg)
            if not (int(self.task.get("priority", 0)) > 0 and not self.task.get("done")):
                self._prio_bar.configure(fg_color=bg)
        except tk.TclError:
            pass

    def refresh_theme(self, font_size: Optional[int] = None) -> None:
        if font_size is not None:
            self._font_size = font_size
        done = bool(self.task.get("done"))
        priority = int(self.task.get("priority", 0)) > 0
        card_bg = COLORS.get("surface_card", COLORS["surface"])
        self._card_bg = card_bg
        self._hovered = False
        self._target_color = COLORS["text_faint"] if done else COLORS["text"]
        self._color = self._target_color

        self.configure(fg_color=card_bg, border_color=COLORS["border"])
        self._prio_bar.configure(
            fg_color=COLORS["warning"] if (priority and not done) else card_bg
        )
        self.checkbox.configure(
            border_color=COLORS["text_faint"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
        )
        self.label.configure(
            font=_task_font(done, self._font_size),
            text_color=self._target_color,
        )
        self.star_button.refresh_theme(
            bg=card_bg,
            fg=COLORS["text_faint"],
            active_fg=COLORS.get("warning", COLORS["accent"]),
        )
        self.delete_button.refresh_theme(bg=card_bg, fg=COLORS["text_faint"])

    def set_wraplength(self, wrap: int) -> None:
        try:
            self.label.configure(wraplength=max(105, int(wrap)))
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
        priority = int(self.task.get("priority", 0)) > 0
        self._prio_bar.configure(
            fg_color=COLORS["warning"] if (priority and not done) else self._card_bg
        )
        self.label.configure(font=_task_font(done, self._font_size))
        self._animate_color(COLORS["text_faint"] if done else COLORS["text"])
        self._on_changed()

    def _toggle_priority(self) -> None:
        new_val = self.store.toggle_task_priority(str(self.task.get("id")))
        if new_val is not None:
            self.task["priority"] = new_val
            self.star_button.set_active(new_val > 0)
            done = bool(self.task.get("done"))
            self._prio_bar.configure(
                fg_color=COLORS["warning"] if (new_val > 0 and not done) else self._card_bg
            )
            self._on_changed()

    def _start_edit(self, _event=None) -> None:
        if self._edit_entry is not None:
            return
        self.label.grid_remove()
        entry = ctk.CTkEntry(
            self,
            fg_color=COLORS["bg"],
            border_color=COLORS["accent"],
            border_width=1,
            corner_radius=7,
            height=26,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=self._font_size),
        )
        entry.insert(0, str(self.task.get("text", "")))
        entry.grid(row=0, column=2, sticky="ew", pady=4)
        entry.focus_set()
        entry.select_range(0, "end")
        entry.bind("<Return>", lambda _e: self._commit_edit())
        entry.bind("<Escape>", lambda _e: self._cancel_edit())
        entry.bind("<FocusOut>", lambda _e: self._commit_edit())
        self._edit_entry = entry

    def _commit_edit(self) -> str:
        if self._edit_entry is None:
            return "break"
        entry = self._edit_entry
        self._edit_entry = None
        new_text = entry.get().strip()
        try:
            entry.destroy()
        except tk.TclError:
            pass
        if new_text and self.store.update_task_text(str(self.task.get("id")), new_text):
            self.task["text"] = new_text
            self.label.configure(text=new_text)
            self._on_changed()
        self.label.grid()
        return "break"

    def _cancel_edit(self) -> str:
        if self._edit_entry is None:
            return "break"
        entry = self._edit_entry
        self._edit_entry = None
        try:
            entry.destroy()
        except tk.TclError:
            pass
        self.label.grid()
        return "break"

    def _delete(self) -> None:
        self.store.delete_task(str(self.task.get("id")))
        self._on_deleted()


class TaskList(ctk.CTkScrollableFrame):
    """Scrollable checklist bound to a :class:`Store`, supporting filters and search."""

    def __init__(
        self,
        master: tk.Misc,
        store: Store,
        on_change: Optional[Callable[[], None]] = None,
        wraplength: int = 210,
        font_size: int = 13,
        **kwargs,
    ) -> None:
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
        self._font_size = font_size
        self._filter = store.settings.get("task_filter", "all")
        self._search = ""
        self._on_change = on_change or (lambda: None)
        self._rebuild_job: Optional[str] = None
        self.rebuild(animate=True)

    def refresh_theme(self, font_size: Optional[int] = None) -> None:
        if font_size is not None:
            self._font_size = font_size
        self.configure(
            fg_color=COLORS["bg"],
            scrollbar_button_color=COLORS["surface"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        for child in self.winfo_children():
            if isinstance(child, TaskRow):
                child.refresh_theme(font_size=self._font_size)
            elif isinstance(child, ctk.CTkLabel):
                child.configure(text_color=COLORS["text_faint"])

    def set_filter(self, mode: str) -> None:
        if mode not in ("all", "active", "done"):
            mode = "all"
        if mode != self._filter:
            self._filter = mode
            self.store.settings["task_filter"] = mode
            self.store.touch()
            self.rebuild(animate=False)

    def set_search(self, query: str) -> int:
        self._search = (query or "").strip().lower()
        self.rebuild(animate=False)
        return len(self._visible_tasks())

    def _visible_tasks(self) -> List[Dict[str, Any]]:
        tasks = self.store.tasks
        ordered = sorted(
            tasks,
            key=lambda t: (bool(t.get("done")), 0 if int(t.get("priority", 0)) > 0 else 1),
        )
        result: List[Dict[str, Any]] = []
        for t in ordered:
            done = bool(t.get("done"))
            if self._filter == "active" and done:
                continue
            if self._filter == "done" and not done:
                continue
            if self._search and self._search not in str(t.get("text", "")).lower():
                continue
            result.append(t)
        return result

    def rebuild(self, animate: bool = False, newest_id: Optional[str] = None) -> None:
        if self._rebuild_job is not None:
            try:
                self.after_cancel(self._rebuild_job)
            except Exception:
                pass
            self._rebuild_job = None

        for child in self.winfo_children():
            child.destroy()

        tasks = self._visible_tasks()
        if not tasks:
            if not self.store.tasks:
                msg = "No tasks yet.\nType above and press Enter.\nTip: start with '! ' for priority."
            elif self._search:
                msg = "No tasks match your search."
            elif self._filter == "active":
                msg = "All tasks completed!"
            else:
                msg = "No completed tasks yet."
            hint = ctk.CTkLabel(
                self,
                text=msg,
                text_color=COLORS["text_faint"],
                justify="left",
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            )
            hint.pack(anchor="w", padx=12, pady=16)
        else:
            for task in tasks:
                is_new = newest_id is not None and task.get("id") == newest_id
                row = TaskRow(
                    self,
                    task,
                    self.store,
                    self._row_changed,
                    self._row_deleted,
                    font_size=self._font_size,
                    animate_in=animate,
                    highlight_new=is_new,
                )
                row.pack(fill="x", padx=4, pady=3)
        self._on_change()

    def set_wraplength(self, wrap: int) -> None:
        wrap = max(105, int(wrap))
        if wrap == self._wrap:
            return
        self._wrap = wrap
        for child in self.winfo_children():
            if isinstance(child, TaskRow):
                child.set_wraplength(wrap)

    def _row_changed(self) -> None:
        self._on_change()
        if self._filter != "all":
            if self._rebuild_job is not None:
                try:
                    self.after_cancel(self._rebuild_job)
                except Exception:
                    pass
            self._rebuild_job = self.after(220, lambda: self.rebuild(animate=False))

    def _row_deleted(self) -> None:
        self._on_change()
        if self._rebuild_job is not None:
            try:
                self.after_cancel(self._rebuild_job)
            except Exception:
                pass
        self._rebuild_job = self.after(15, lambda: self.rebuild(animate=False))

    def add(self, text: str) -> bool:
        task = self.store.add_task(text)
        if task is None:
            return False
        self.rebuild(animate=False, newest_id=task["id"])
        return True

    def clear_completed(self) -> int:
        removed = self.store.clear_completed()
        if removed:
            self.rebuild(animate=False)
        return removed
