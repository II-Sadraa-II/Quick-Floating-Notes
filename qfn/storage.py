"""Persistence: load, validate and auto-save the app state as JSON.

Design notes
------------
* Every mutation goes through a setter or method that calls :meth:`Store.touch`.
* ``touch()`` restarts a 500 ms debounce timer, so typing never causes one disk
  write per keystroke.
* Writes are atomic (temp file + ``os.replace``), so a crash mid-write can never
  leave a half-written JSON file behind.
* A damaged file is moved aside instead of overwritten, so nothing is lost.
* State v1 (single ``notes`` string) is migrated seamlessly into v2 multi-note
  pages while keeping ``store.notes`` working as the active page's text.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import (
    AUTOSAVE_DEBOUNCE_MS,
    DEFAULT_FONT_SIZE,
    DEFAULT_SIZE,
    DEFAULT_THEME,
    MAX_FONT_SIZE,
    MAX_OPACITY,
    MAX_WINDOW_HEIGHT,
    MAX_WINDOW_WIDTH,
    MIN_FONT_SIZE,
    MIN_OPACITY,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    data_file,
    size_keys,
    theme_keys,
)

STATE_VERSION = 2
MAX_NOTE_TITLE = 28


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _make_note(title: str = "Scratch", content: str = "") -> Dict[str, Any]:
    clean_title = (title or "Note").strip()[:MAX_NOTE_TITLE] or "Note"
    return {
        "id": uuid.uuid4().hex,
        "title": clean_title,
        "content": "" if content is None else str(content),
        "updated": _now_iso(),
    }


def default_state() -> Dict[str, Any]:
    """A fresh, valid state. Every key here exists after load() as well."""
    first_note = _make_note("Scratch", "")
    return {
        "version": STATE_VERSION,
        "notes": "",
        "note_pages": [first_note],
        "tasks": [],
        "settings": {
            "pinned": True,
            "opacity": 0.95,
            "tab": "notes",
            "size": DEFAULT_SIZE,
            "custom_size": None,
            "pos": None,
            "theme": DEFAULT_THEME,
            "font_size": DEFAULT_FONT_SIZE,
            "mono_mode": False,
            "markdown_hl": True,
            "active_note_id": first_note["id"],
            "auto_shade": False,
            "task_filter": "all",
        },
    }


def _clean_note_pages(raw_pages: Any, legacy_notes: Any) -> List[Dict[str, Any]]:
    """Sanitize note pages, migrating a v1 ``notes`` string if needed."""
    pages: List[Dict[str, Any]] = []
    if isinstance(raw_pages, list):
        seen_ids = set()
        for item in raw_pages:
            if not isinstance(item, dict):
                continue
            nid = str(item.get("id") or uuid.uuid4().hex)
            if nid in seen_ids:
                nid = uuid.uuid4().hex
            seen_ids.add(nid)
            title = str(item.get("title") or "Note").strip()[:MAX_NOTE_TITLE] or "Note"
            content = "" if item.get("content") is None else str(item.get("content"))
            updated = str(item.get("updated") or _now_iso())
            pages.append(
                {
                    "id": nid,
                    "title": title,
                    "content": content,
                    "updated": updated,
                }
            )
    if not pages:
        legacy_text = "" if legacy_notes is None else str(legacy_notes)
        pages.append(_make_note("Scratch", legacy_text))
    return pages


def _clean_tasks(raw: Any) -> List[Dict[str, Any]]:
    """Accept only well-formed tasks; tolerate older/simpler shapes."""
    tasks: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return tasks
    for item in raw:
        if isinstance(item, str):  # a plain list of strings is still usable
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "") or "").strip()
        if not text:
            continue
        try:
            priority = int(item.get("priority", 0))
        except (TypeError, ValueError):
            priority = 0
        tasks.append(
            {
                "id": str(item.get("id") or uuid.uuid4().hex),
                "text": text,
                "done": bool(item.get("done", False)),
                "priority": 1 if priority > 0 else 0,
                "created": str(item.get("created") or _now_iso()),
            }
        )
    return tasks


def _clean_settings(raw: Any, valid_note_ids: List[str]) -> Dict[str, Any]:
    """Merge stored settings over the defaults, ignoring junk values."""
    base: Dict[str, Any] = dict(default_state()["settings"])
    base["active_note_id"] = valid_note_ids[0]
    if not isinstance(raw, dict):
        return base

    if "pinned" in raw:
        base["pinned"] = bool(raw["pinned"])

    try:
        opacity = float(raw.get("opacity", base["opacity"]))
    except (TypeError, ValueError):
        opacity = base["opacity"]
    base["opacity"] = min(MAX_OPACITY, max(MIN_OPACITY, opacity))

    if raw.get("tab") in ("notes", "tasks"):
        base["tab"] = raw["tab"]

    if raw.get("size") in size_keys():
        base["size"] = raw["size"]

    custom_size = raw.get("custom_size")
    if isinstance(custom_size, (list, tuple)) and len(custom_size) == 2:
        try:
            cw = max(MIN_WINDOW_WIDTH, min(MAX_WINDOW_WIDTH, int(custom_size[0])))
            ch = max(MIN_WINDOW_HEIGHT, min(MAX_WINDOW_HEIGHT, int(custom_size[1])))
            base["custom_size"] = [cw, ch]
        except (TypeError, ValueError):
            base["custom_size"] = None

    pos = raw.get("pos")
    if isinstance(pos, (list, tuple)) and len(pos) == 2:
        try:
            base["pos"] = [int(pos[0]), int(pos[1])]
        except (TypeError, ValueError):
            base["pos"] = None

    if raw.get("theme") in theme_keys():
        base["theme"] = raw["theme"]

    try:
        font_size = int(raw.get("font_size", base["font_size"]))
    except (TypeError, ValueError):
        font_size = base["font_size"]
    base["font_size"] = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, font_size))

    if "mono_mode" in raw:
        base["mono_mode"] = bool(raw["mono_mode"])
    if "markdown_hl" in raw:
        base["markdown_hl"] = bool(raw["markdown_hl"])
    if "auto_shade" in raw:
        base["auto_shade"] = bool(raw["auto_shade"])
    if raw.get("task_filter") in ("all", "active", "done"):
        base["task_filter"] = raw["task_filter"]

    active_id = raw.get("active_note_id")
    if isinstance(active_id, str) and active_id in valid_note_ids:
        base["active_note_id"] = active_id

    return base


class Store:
    """Owns the in-memory state and writes it to disk after a short pause."""

    def __init__(
        self,
        path: Optional[Path] = None,
        debounce_ms: int = AUTOSAVE_DEBOUNCE_MS,
        on_saved: Optional[Callable[[bool, Optional[str]], None]] = None,
    ) -> None:
        self.path = Path(path) if path else data_file()
        self.debounce_ms = max(50, int(debounce_ms))
        self.state: Dict[str, Any] = default_state()
        self.problems: List[str] = []
        self.on_saved = on_saved
        self.last_saved: Optional[float] = None
        self.last_error: Optional[str] = None
        self._lock = threading.RLock()
        self._timer: Optional[threading.Timer] = None

    # ------------------------------------------------------------------ load
    def load(self) -> Dict[str, Any]:
        """Read the JSON file, repairing or quarantining anything unusable."""
        try:
            raw_text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return self.state  # first run: defaults, file created on first save
        except OSError as exc:
            self.problems.append(
                f"Saved notes could not be read ({exc}). Starting with an empty note."
            )
            return self.state

        if not raw_text.strip():
            return self.state

        try:
            raw = json.loads(raw_text)
        except ValueError as exc:
            self._quarantine(f"The saved file was damaged ({exc})")
            return self.state

        if not isinstance(raw, dict):
            self._quarantine("The saved file did not contain a note")
            return self.state

        pages = _clean_note_pages(raw.get("note_pages"), raw.get("notes"))
        note_ids = [p["id"] for p in pages]
        settings = _clean_settings(raw.get("settings"), note_ids)
        active = next((p for p in pages if p["id"] == settings["active_note_id"]), pages[0])

        self.state = {
            "version": STATE_VERSION,
            "notes": active["content"],
            "note_pages": pages,
            "tasks": _clean_tasks(raw.get("tasks")),
            "settings": settings,
        }
        return self.state

    def _quarantine(self, reason: str) -> None:
        """Keep a damaged file for the user instead of silently overwriting it."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.stem}.damaged-{stamp}{self.path.suffix}")
        try:
            self.path.replace(backup)
            self.problems.append(f"{reason}. The old file was kept as {backup.name}.")
        except OSError:
            self.problems.append(f"{reason}. A backup copy could not be made.")

    # --------------------------------------------------------------- accessors
    @property
    def note_pages(self) -> List[Dict[str, Any]]:
        return self.state["note_pages"]

    @property
    def active_note(self) -> Dict[str, Any]:
        pages = self.state["note_pages"]
        if not pages:
            pages.append(_make_note("Scratch", ""))
        active_id = self.state["settings"].get("active_note_id")
        for page in pages:
            if page["id"] == active_id:
                return page
        self.state["settings"]["active_note_id"] = pages[0]["id"]
        return pages[0]

    @property
    def notes(self) -> str:
        return self.active_note["content"]

    @notes.setter
    def notes(self, value: Optional[str]) -> None:
        value = "" if value is None else str(value)
        page = self.active_note
        if value != page["content"]:
            page["content"] = value
            page["updated"] = _now_iso()
            self.state["notes"] = value
            self.touch()

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        return self.state["tasks"]

    @property
    def settings(self) -> Dict[str, Any]:
        return self.state["settings"]

    # ------------------------------------------------------------ multi-notes
    def select_note(self, note_id: str) -> Optional[Dict[str, Any]]:
        for page in self.state["note_pages"]:
            if page["id"] == note_id:
                self.state["settings"]["active_note_id"] = note_id
                self.state["notes"] = page["content"]
                self.touch()
                return page
        return None

    def add_note(self, title: Optional[str] = None, content: str = "") -> Dict[str, Any]:
        if not title:
            index = len(self.state["note_pages"]) + 1
            title = f"Note {index}"
        page = _make_note(title, content)
        self.state["note_pages"].append(page)
        self.state["settings"]["active_note_id"] = page["id"]
        self.state["notes"] = page["content"]
        self.touch()
        return page

    def rename_note(self, note_id: str, new_title: str) -> bool:
        clean = (new_title or "").strip()[:MAX_NOTE_TITLE]
        if not clean:
            return False
        for page in self.state["note_pages"]:
            if page["id"] == note_id:
                if page["title"] != clean:
                    page["title"] = clean
                    page["updated"] = _now_iso()
                    self.touch()
                return True
        return False

    def delete_note(self, note_id: str) -> bool:
        pages = self.state["note_pages"]
        if len(pages) <= 1:
            return False
        idx = next((i for i, p in enumerate(pages) if p["id"] == note_id), None)
        if idx is None:
            return False
        pages.pop(idx)
        if self.state["settings"].get("active_note_id") == note_id:
            next_idx = min(idx, len(pages) - 1)
            self.state["settings"]["active_note_id"] = pages[next_idx]["id"]
            self.state["notes"] = pages[next_idx]["content"]
        self.touch()
        return True

    # ------------------------------------------------------------------ tasks
    def add_task(self, text: str, priority: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Add a task at the top. Prefixing ``! `` marks it high-priority."""
        text = (text or "").strip()
        if not text:
            return None
        detected_priority = 0
        if text.startswith("! ") and len(text) > 2:
            text = text[2:].strip()
            detected_priority = 1
        final_priority = 1 if (priority if priority is not None else detected_priority) > 0 else 0
        task = {
            "id": uuid.uuid4().hex,
            "text": text,
            "done": False,
            "priority": final_priority,
            "created": _now_iso(),
        }
        self.state["tasks"].insert(0, task)
        self.touch()
        return task

    def set_task_done(self, task_id: str, done: bool) -> bool:
        for task in self.state["tasks"]:
            if task.get("id") == task_id:
                if bool(task.get("done")) != bool(done):
                    task["done"] = bool(done)
                    self.touch()
                return True
        return False

    def update_task_text(self, task_id: str, text: str) -> bool:
        clean = (text or "").strip()
        if not clean:
            return False
        for task in self.state["tasks"]:
            if task.get("id") == task_id:
                if task.get("text") != clean:
                    task["text"] = clean
                    self.touch()
                return True
        return False

    def toggle_task_priority(self, task_id: str) -> Optional[int]:
        for task in self.state["tasks"]:
            if task.get("id") == task_id:
                new_val = 0 if int(task.get("priority", 0)) > 0 else 1
                task["priority"] = new_val
                self.touch()
                return new_val
        return None

    def move_task(self, task_id: str, delta: int) -> bool:
        tasks = self.state["tasks"]
        idx = next((i for i, t in enumerate(tasks) if t.get("id") == task_id), None)
        if idx is None:
            return False
        target = idx + delta
        if not (0 <= target < len(tasks)):
            return False
        tasks[idx], tasks[target] = tasks[target], tasks[idx]
        self.touch()
        return True

    def delete_task(self, task_id: str) -> bool:
        remaining = [t for t in self.state["tasks"] if t.get("id") != task_id]
        if len(remaining) == len(self.state["tasks"]):
            return False
        self.state["tasks"] = remaining
        self.touch()
        return True

    def clear_completed(self) -> int:
        remaining = [t for t in self.state["tasks"] if not t.get("done")]
        removed = len(self.state["tasks"]) - len(remaining)
        if removed:
            self.state["tasks"] = remaining
            self.touch()
        return removed

    def counts(self) -> Tuple[int, int]:
        total = len(self.state["tasks"])
        done = sum(1 for t in self.state["tasks"] if t.get("done"))
        return done, total

    # ----------------------------------------------------------------- export
    def export_markdown(self, include_all_notes: bool = True) -> str:
        """Render notes and tasks as clean Markdown for sharing or backup."""
        sections: List[str] = []
        pages = self.state["note_pages"] if include_all_notes else [self.active_note]
        for page in pages:
            title = page.get("title") or "Note"
            body = (page.get("content") or "").rstrip()
            sections.append(f"# {title}\n\n{body}" if body else f"# {title}")
        if self.state["tasks"]:
            lines = []
            for t in self.state["tasks"]:
                mark = "x" if t.get("done") else " "
                star = "! " if int(t.get("priority", 0)) > 0 else ""
                lines.append(f"- [{mark}] {star}{t.get('text', '')}")
            sections.append("## Tasks\n\n" + "\n".join(lines))
        return "\n\n---\n\n".join(sections).strip() + "\n"

    # ------------------------------------------------------------- save cycle
    def touch(self) -> None:
        """Mark the state dirty and (re)start the debounce timer."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(self.debounce_ms / 1000.0, self.flush)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def flush(self) -> bool:
        """Write immediately, cancelling any pending debounce. True on success."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            ok, error = self._write()
            if ok:
                self.last_saved = time.time()
                self.last_error = None
            else:
                self.last_error = error
        if self.on_saved is not None:
            try:
                self.on_saved(ok, error)
            except Exception:  # callback problems must never break saving
                pass
        return ok

    def _write(self) -> Tuple[bool, Optional[str]]:
        with self._lock:
            data = json.loads(json.dumps(self.state))
            data["version"] = STATE_VERSION
            data["notes"] = self.notes
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
            return True, None
        except OSError as exc:
            return False, str(exc)
