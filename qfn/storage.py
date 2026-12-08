"""Persistence: load, validate and auto-save the app state as JSON.

Design notes
------------
* Every mutation goes through a setter or method that calls :meth:`Store.touch`.
* ``touch()`` restarts a 500 ms debounce timer, so typing never causes one disk
  write per keystroke.
* Writes are atomic (temp file + ``os.replace``), so a crash mid-write can never
  leave a half-written JSON file behind.
* A damaged file is moved aside instead of overwritten, so nothing is lost.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import AUTOSAVE_DEBOUNCE_MS, DEFAULT_SIZE, size_keys, data_file

STATE_VERSION = 1


def default_state() -> Dict[str, Any]:
    """A fresh, valid state. Every key here exists after load() as well."""
    return {
        "version": STATE_VERSION,
        "notes": "",
        "tasks": [],
        "settings": {
            "pinned": True,
            "opacity": 0.95,
            "tab": "notes",
            "size": DEFAULT_SIZE,  # window size preset key
            "pos": None,  # [x, y] of the window on screen
        },
    }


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
        tasks.append(
            {
                "id": str(item.get("id") or uuid.uuid4().hex),
                "text": text,
                "done": bool(item.get("done", False)),
                "created": str(item.get("created") or time.strftime("%Y-%m-%dT%H:%M:%S")),
            }
        )
    return tasks


def _clean_settings(raw: Any) -> Dict[str, Any]:
    """Merge stored settings over the defaults, ignoring junk values."""
    base: Dict[str, Any] = dict(default_state()["settings"])
    if not isinstance(raw, dict):
        return base
    if "pinned" in raw:
        base["pinned"] = bool(raw["pinned"])
    try:
        opacity = float(raw.get("opacity", base["opacity"]))
    except (TypeError, ValueError):
        opacity = base["opacity"]
    base["opacity"] = min(1.0, max(0.7, opacity))
    if raw.get("tab") in ("notes", "tasks"):
        base["tab"] = raw["tab"]
    if raw.get("size") in size_keys():
        base["size"] = raw["size"]
    pos = raw.get("pos")
    if isinstance(pos, (list, tuple)) and len(pos) == 2:
        try:
            base["pos"] = [int(pos[0]), int(pos[1])]
        except (TypeError, ValueError):
            base["pos"] = None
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
            self.problems.append(f"Saved notes could not be read ({exc}). Starting with an empty note.")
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

        self.state = {
            "version": STATE_VERSION,
            "notes": str(raw.get("notes", "") or ""),
            "tasks": _clean_tasks(raw.get("tasks")),
            "settings": _clean_settings(raw.get("settings")),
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
    def notes(self) -> str:
        return self.state["notes"]

    @notes.setter
    def notes(self, value: Optional[str]) -> None:
        value = "" if value is None else str(value)
        if value != self.state["notes"]:
            self.state["notes"] = value
            self.touch()

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        return self.state["tasks"]

    @property
    def settings(self) -> Dict[str, Any]:
        return self.state["settings"]

    # ------------------------------------------------------------------ tasks
    def add_task(self, text: str) -> Optional[Dict[str, Any]]:
        """Add a task at the top, so a new item is visible without scrolling."""
        text = (text or "").strip()
        if not text:
            return None
        task = {
            "id": uuid.uuid4().hex,
            "text": text,
            "done": False,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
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
        data = dict(self.state)
        data["version"] = STATE_VERSION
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
