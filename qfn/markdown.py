"""Lightweight live Markdown styling and smart editor behaviours for Tk Text.

All parsing is pure-Python and line-based so it can run on every edit without
lag and be unit-tested without a Tk root.
"""

from __future__ import annotations

import re
import time
import tkinter as tk
import webbrowser
from typing import List, Optional, Tuple

import customtkinter as ctk

from .anim import ease_out_quart, mix
from .config import COLORS, FONT_FAMILY, FONT_MONO

Span = Tuple[str, int, int, int]  # (tag_name, line_no_1based, col_start, col_end)

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")
_CHECK_RE = re.compile(r"^(\s*[-*+]\s+\[([ xX])\]\s+)(.*)$")
_BULLET_RE = re.compile(r"^(\s*(?:[-*+]|\d+\.)\s+)(.*)$")
_QUOTE_RE = re.compile(r"^(\s*>\s?)(.*)$")
_CODE_FENCE_RE = re.compile(r"^\s*```")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")
_STRIKE_RE = re.compile(r"~~([^~\n]+?)~~")
_URL_RE = re.compile(r"https?://[^\s<>()\[\]\"']+")

_CONT_CHECK_RE = re.compile(r"^(\s*)([-*+])\s+\[[ xX]\]\s+(.*)$")
_CONT_BULLET_RE = re.compile(r"^(\s*)([-*+])\s+(.*)$")
_CONT_NUM_RE = re.compile(r"^(\s*)(\d+)\.\s+(.*)$")
_CONT_QUOTE_RE = re.compile(r"^(\s*)>\s?(.*)$")

ALL_MD_TAGS = (
    "md_h1",
    "md_h2",
    "md_h3",
    "md_bold",
    "md_italic",
    "md_strike",
    "md_code",
    "md_codeblock",
    "md_quote",
    "md_bullet",
    "md_check_done",
    "md_link",
    "md_dim",
)


def parse_markdown_spans(text: str) -> List[Span]:
    """Return ``(tag, line_1based, col_start, col_end)`` spans for ``text``."""
    spans: List[Span] = []
    if not text:
        return spans

    in_fence = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        length = len(line)
        if _CODE_FENCE_RE.match(line):
            spans.append(("md_dim", line_no, 0, length))
            in_fence = not in_fence
            continue

        if in_fence:
            spans.append(("md_codeblock", line_no, 0, length))
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            spans.append(("md_dim", line_no, 0, level + 1))
            spans.append((f"md_h{level}", line_no, level + 1, length))
            for m in _URL_RE.finditer(line):
                spans.append(("md_link", line_no, m.start(), m.end()))
            continue

        quote = _QUOTE_RE.match(line)
        if quote:
            spans.append(("md_bullet", line_no, 0, len(quote.group(1))))
            spans.append(("md_quote", line_no, len(quote.group(1)), length))

        check = _CHECK_RE.match(line)
        if check:
            prefix, state, _body = check.groups()
            spans.append(("md_bullet", line_no, 0, len(prefix)))
            if state.lower() == "x":
                spans.append(("md_check_done", line_no, len(prefix), length))
        else:
            bullet = _BULLET_RE.match(line)
            if bullet:
                spans.append(("md_bullet", line_no, 0, len(bullet.group(1))))

        code_ranges: List[Tuple[int, int]] = []
        for m in _INLINE_CODE_RE.finditer(line):
            code_ranges.append((m.start(), m.end()))
            spans.append(("md_dim", line_no, m.start(), m.start() + 1))
            spans.append(("md_code", line_no, m.start() + 1, m.end() - 1))
            spans.append(("md_dim", line_no, m.end() - 1, m.end()))

        def _in_code(s: int, e: int) -> bool:
            return any(cs <= s and e <= ce for cs, ce in code_ranges)

        for m in _BOLD_RE.finditer(line):
            if not _in_code(m.start(), m.end()):
                spans.append(("md_dim", line_no, m.start(), m.start() + 2))
                spans.append(("md_bold", line_no, m.start() + 2, m.end() - 2))
                spans.append(("md_dim", line_no, m.end() - 2, m.end()))

        for m in _ITALIC_RE.finditer(line):
            if not _in_code(m.start(), m.end()):
                spans.append(("md_dim", line_no, m.start(), m.start() + 1))
                spans.append(("md_italic", line_no, m.start() + 1, m.end() - 1))
                spans.append(("md_dim", line_no, m.end() - 1, m.end()))

        for m in _STRIKE_RE.finditer(line):
            if not _in_code(m.start(), m.end()):
                spans.append(("md_dim", line_no, m.start(), m.start() + 2))
                spans.append(("md_strike", line_no, m.start() + 2, m.end() - 2))
                spans.append(("md_dim", line_no, m.end() - 2, m.end()))

        for m in _URL_RE.finditer(line):
            if not _in_code(m.start(), m.end()):
                spans.append(("md_link", line_no, m.start(), m.end()))

    return spans


def next_list_continuation(line: str) -> Tuple[Optional[str], bool]:
    """Compute what ``Enter`` should insert at the end of ``line``.

    Returns ``(insertion, clear_current_line)``:
    * ``(None, False)`` -> normal newline
    * ``("", True)`` -> current line is an empty list prefix, clear it instead
    * ``(prefix, False)`` -> insert newline + ``prefix``
    """
    for regex, kind in (
        (_CONT_CHECK_RE, "check"),
        (_CONT_BULLET_RE, "bullet"),
        (_CONT_NUM_RE, "num"),
        (_CONT_QUOTE_RE, "quote"),
    ):
        match = regex.match(line)
        if not match:
            continue
        if kind == "check":
            indent, marker, rest = match.groups()
            if not rest.strip():
                return "", True
            return f"{indent}{marker} [ ] ", False
        if kind == "bullet":
            indent, marker, rest = match.groups()
            if not rest.strip():
                return "", True
            return f"{indent}{marker} ", False
        if kind == "num":
            indent, num_str, rest = match.groups()
            if not rest.strip():
                return "", True
            return f"{indent}{int(num_str) + 1}. ", False
        if kind == "quote":
            indent, rest = match.groups()
            if not rest.strip():
                return "", True
            return f"{indent}> ", False
    return None, False


def toggle_line_checkbox(line: str) -> str:
    """Toggle ``- [ ]`` <-> ``- [x]`` on ``line``, or prepend ``- [ ] ``."""
    match = re.match(r"^(\s*[-*+]\s+\[)([ xX])(\]\s*)(.*)$", line)
    if match:
        prefix, state, mid, rest = match.groups()
        next_state = " " if state.lower() == "x" else "x"
        return f"{prefix}{next_state}{mid}{rest}"
    bullet = re.match(r"^(\s*[-*+]\s+)(.*)$", line)
    if bullet:
        return f"{bullet.group(1)}[ ] {bullet.group(2)}"
    leading = re.match(r"^(\s*)(.*)$", line)
    indent, rest = leading.groups() if leading else ("", line)
    return f"{indent}- [ ] {rest}"


class MarkdownEditorHelper:
    """Applies live Markdown tag styling, typing ink glow, and smart editor shortcuts."""

    INK_MS = 260.0

    def __init__(self, textbox: ctk.CTkTextbox) -> None:
        self._ctk_box = textbox
        self._text: Optional[tk.Text] = getattr(textbox, "_textbox", None)
        self._font_size = 13
        self._mono_mode = False
        self._enabled = True
        self._ink_enabled = True
        self._ink_seq = 0
        self._ink_spans: List[Tuple[str, float]] = []
        self._ink_job: Optional[str] = None
        self._pre_insert: Optional[str] = None
        self._setup_link_bindings()
        self._setup_ink_bindings()

    def _setup_link_bindings(self) -> None:
        if self._text is None:
            return
        self._text.tag_bind("md_link", "<Button-1>", self._on_link_click)
        self._text.tag_bind("md_link", "<Enter>", self._on_link_enter)
        self._text.tag_bind("md_link", "<Leave>", self._on_link_leave)

    def _setup_ink_bindings(self) -> None:
        if self._text is None:
            return
        self._text.bind("<KeyPress>", self._on_key_press, add="+")

    def set_ink_enabled(self, enabled: bool) -> None:
        self._ink_enabled = bool(enabled)
        if not self._ink_enabled:
            self.clear_ink()

    def clear_ink(self) -> None:
        if self._ink_job is not None and self._text is not None:
            try:
                self._text.after_cancel(self._ink_job)
            except Exception:
                pass
        self._ink_job = None
        if self._text is not None:
            for tag, _t0 in self._ink_spans:
                try:
                    self._text.tag_delete(tag)
                except tk.TclError:
                    pass
        self._ink_spans.clear()

    def _on_key_press(self, event: tk.Event) -> None:
        if not self._ink_enabled or self._text is None:
            return
        # Ignore modifier-only keys, navigation, deletion, or Ctrl/Alt shortcuts
        if event.state & (0x0004 | 0x0008 | 0x20000):
            return
        if not event.char or ord(event.char) < 32:
            return
        try:
            pre = self._text.index("insert")
            self._text.after(1, lambda p=pre: self._capture_typed(p))
        except tk.TclError:
            pass

    def _capture_typed(self, pre_idx: str) -> None:
        if self._text is None or not self._ink_enabled:
            return
        try:
            cur = self._text.index("insert")
            if not self._text.compare(cur, ">", pre_idx):
                return
            inserted = self._text.get(pre_idx, cur)
            if not inserted or len(inserted) > 40 or not inserted.strip():
                return
            self._ink_seq += 1
            tag = f"ink_{self._ink_seq}"
            card_bg = COLORS.get("surface_card", COLORS["bg"])
            start_col = mix(card_bg, COLORS["accent"], 0.45)
            self._text.tag_add(tag, pre_idx, cur)
            self._text.tag_configure(tag, foreground=start_col)
            self._text.tag_raise(tag)
            self._ink_spans.append((tag, time.perf_counter()))
            if self._ink_job is None:
                self._ink_job = self._text.after(16, self._tick_ink)
        except tk.TclError:
            pass

    def _tick_ink(self) -> None:
        self._ink_job = None
        if self._text is None:
            self._ink_spans.clear()
            return
        try:
            if not self._text.winfo_exists():
                self._ink_spans.clear()
                return
        except tk.TclError:
            self._ink_spans.clear()
            return

        now = time.perf_counter()
        card_bg = COLORS.get("surface_card", COLORS["bg"])
        bloom_start = mix(card_bg, COLORS["accent"], 0.45)
        accent = COLORS["accent"]
        text_col = COLORS["text"]

        remaining: List[Tuple[str, float]] = []
        for tag, t0 in self._ink_spans:
            elapsed_ms = (now - t0) * 1000.0
            raw = min(1.0, max(0.0, elapsed_ms / self.INK_MS))
            p = ease_out_quart(raw)
            if raw >= 1.0:
                try:
                    self._text.tag_delete(tag)
                except tk.TclError:
                    pass
                continue
            if p < 0.35:
                col = mix(bloom_start, accent, p / 0.35)
            else:
                col = mix(accent, text_col, (p - 0.35) / 0.65)
            try:
                self._text.tag_configure(tag, foreground=col)
                remaining.append((tag, t0))
            except tk.TclError:
                pass

        self._ink_spans = remaining
        if self._ink_spans:
            self._ink_job = self._text.after(16, self._tick_ink)

    def configure_style(self, font_size: int, mono_mode: bool, enabled: bool) -> None:
        self._font_size = font_size
        self._mono_mode = mono_mode
        self._enabled = enabled
        family = FONT_MONO if mono_mode else FONT_FAMILY

        self._ctk_box.configure(font=ctk.CTkFont(family=family, size=font_size))
        if self._text is None:
            return

        self._text.configure(
            fg=COLORS["text"],
            bg=COLORS.get("surface_card", COLORS["bg"]),
            insertbackground=COLORS["text"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["text"],
        )

        # Configure Tk tags for subtle, zero-flicker inline Markdown highlighting.
        self._text.tag_configure(
            "md_h1",
            font=(family, font_size + 4, "bold"),
            foreground=COLORS["accent"],
        )
        self._text.tag_configure(
            "md_h2",
            font=(family, font_size + 2, "bold"),
            foreground=COLORS["text"],
        )
        self._text.tag_configure(
            "md_h3",
            font=(family, font_size + 1, "bold"),
            foreground=COLORS["text_muted"],
        )
        self._text.tag_configure("md_bold", font=(family, font_size, "bold"))
        self._text.tag_configure("md_italic", font=(family, font_size, "italic"))
        self._text.tag_configure(
            "md_strike",
            font=(family, font_size, "overstrike"),
            foreground=COLORS["text_faint"],
        )
        self._text.tag_configure(
            "md_code",
            font=(FONT_MONO, max(10, font_size - 1)),
            foreground=COLORS["accent"],
            background=COLORS.get("code_bg", COLORS["surface"]),
        )
        self._text.tag_configure(
            "md_codeblock",
            font=(FONT_MONO, max(10, font_size - 1)),
            foreground=COLORS["text_muted"],
            background=COLORS.get("code_bg", COLORS["surface"]),
        )
        self._text.tag_configure(
            "md_quote",
            foreground=COLORS["text_muted"],
            font=(family, font_size, "italic"),
        )
        self._text.tag_configure(
            "md_bullet",
            foreground=COLORS["accent"],
            font=(FONT_MONO, font_size, "bold"),
        )
        self._text.tag_configure(
            "md_check_done",
            foreground=COLORS["text_faint"],
            font=(family, font_size, "overstrike"),
        )
        self._text.tag_configure(
            "md_link",
            foreground=COLORS["accent"],
            underline=True,
        )
        self._text.tag_configure("md_dim", foreground=COLORS["text_faint"])
        self._text.tag_configure(
            "search_hit",
            background=COLORS["accent_soft"],
            foreground=COLORS["text"],
        )
        self._text.tag_configure(
            "search_current",
            background=COLORS["accent"],
            foreground="#FFFFFF",
        )

        # Ensure inline code and links sit cleanly over heading/done styles.
        self._text.tag_raise("md_code")
        self._text.tag_raise("md_link")
        self._text.tag_raise("search_hit")
        self._text.tag_raise("search_current")

    def highlight(self) -> None:
        if self._text is None:
            return
        for tag in ALL_MD_TAGS:
            self._text.tag_remove(tag, "1.0", "end")
        if not self._enabled:
            return
        content = self._text.get("1.0", "end-1c")
        for tag, line_no, start_col, end_col in parse_markdown_spans(content):
            if end_col > start_col:
                self._text.tag_add(tag, f"{line_no}.{start_col}", f"{line_no}.{end_col}")

    # ------------------------------------------------------------ search hits
    def highlight_search(self, query: str, current_index: int = 0) -> Tuple[int, Optional[str]]:
        """Highlight all case-insensitive occurrences of ``query``."""
        if self._text is None:
            return 0, None
        self._text.tag_remove("search_hit", "1.0", "end")
        self._text.tag_remove("search_current", "1.0", "end")
        if not query:
            return 0, None

        matches: List[Tuple[str, str]] = []
        start = "1.0"
        qlen = len(query)
        while True:
            pos = self._text.search(query, start, stopindex="end", nocase=True)
            if not pos:
                break
            end = f"{pos}+{qlen}c"
            matches.append((pos, end))
            self._text.tag_add("search_hit", pos, end)
            start = end

        if not matches:
            return 0, None
        idx = current_index % len(matches)
        cur_start, cur_end = matches[idx]
        self._text.tag_add("search_current", cur_start, cur_end)
        self._text.see(cur_start)
        return len(matches), cur_start

    # ------------------------------------------------------------- smart edit
    def on_return(self) -> Optional[str]:
        """Continue markdown lists on Enter; return ``'break'`` if handled."""
        if self._text is None:
            return None
        if self._text.tag_ranges("sel"):
            return None
        insert = self._text.index("insert")
        line_no, col_str = insert.split(".")
        line_text = self._text.get(f"{line_no}.0", f"{line_no}.end")
        # Only auto-continue when cursor is at/near the end of the line content.
        if int(col_str) < len(line_text):
            return None
        prefix, clear_line = next_list_continuation(line_text)
        if clear_line:
            self._text.edit_separator()
            self._text.delete(f"{line_no}.0", f"{line_no}.end")
            return "break"
        if prefix is not None:
            self._text.edit_separator()
            self._text.insert("insert", f"\n{prefix}")
            self._text.see("insert")
            return "break"
        return None

    def wrap_selection(self, left: str, right: Optional[str] = None) -> str:
        """Wrap selected text with markdown delimiters (or insert an empty pair)."""
        if self._text is None:
            return "break"
        right = left if right is None else right
        self._text.edit_separator()
        try:
            sel_start = self._text.index("sel.first")
            sel_end = self._text.index("sel.last")
            selected = self._text.get(sel_start, sel_end)
        except tk.TclError:
            pos = self._text.index("insert")
            self._text.insert(pos, f"{left}{right}")
            self._text.mark_set("insert", f"{pos}+{len(left)}c")
            return "break"

        if selected.startswith(left) and selected.endswith(right) and len(selected) >= len(left) + len(right):
            unwrapped = selected[len(left):len(selected) - len(right)]
            self._text.delete(sel_start, sel_end)
            self._text.insert(sel_start, unwrapped)
            self._text.tag_add("sel", sel_start, f"{sel_start}+{len(unwrapped)}c")
        else:
            wrapped = f"{left}{selected}{right}"
            self._text.delete(sel_start, sel_end)
            self._text.insert(sel_start, wrapped)
            self._text.tag_add(
                "sel",
                f"{sel_start}+{len(left)}c",
                f"{sel_start}+{len(left) + len(selected)}c",
            )
        return "break"

    def toggle_checkbox(self) -> str:
        if self._text is None:
            return "break"
        self._text.edit_separator()
        line_no = self._text.index("insert").split(".")[0]
        line_text = self._text.get(f"{line_no}.0", f"{line_no}.end")
        updated = toggle_line_checkbox(line_text)
        self._text.delete(f"{line_no}.0", f"{line_no}.end")
        self._text.insert(f"{line_no}.0", updated)
        return "break"

    # ------------------------------------------------------------------ links
    def _on_link_enter(self, _event=None) -> None:
        if self._text is not None:
            self._text.configure(cursor="hand2")

    def _on_link_leave(self, _event=None) -> None:
        if self._text is not None:
            self._text.configure(cursor="xterm")

    def _on_link_click(self, event: tk.Event) -> Optional[str]:
        # Require Ctrl+Click so normal editing/selecting inside a URL stays effortless.
        if self._text is None or not (event.state & 0x0004):
            return None
        index = self._text.index(f"@{event.x},{event.y}")
        line_no = index.split(".")[0]
        line_text = self._text.get(f"{line_no}.0", f"{line_no}.end")
        col = int(index.split(".")[1])
        for match in _URL_RE.finditer(line_text):
            if match.start() <= col <= match.end():
                webbrowser.open(match.group(0))
                return "break"
        return None
