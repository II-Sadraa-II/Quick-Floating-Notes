"""Static configuration: paths, curated themes, sizes, dynamic fonts, keybindings.

``COLORS`` is mutated in place by :func:`apply_theme` so live theme switching
works without restarting the app.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

APP_NAME = "Quick Floating Notes"
APP_VERSION = "2.1.0"

# Selectable window sizes: (key, label, width, height).
SIZE_PRESETS: Tuple[Tuple[str, str, int, int], ...] = (
    ("compact", "Compact", 320, 400),
    ("normal", "Normal", 364, 476),
    ("large", "Large", 440, 610),
)
DEFAULT_SIZE = "normal"

# Freeform corner/edge resize limits.
MIN_WINDOW_WIDTH = 310
MIN_WINDOW_HEIGHT = 320
MAX_WINDOW_WIDTH = 960
MAX_WINDOW_HEIGHT = 960

# Height of the window when collapsed to its header bar ("shade" / minimize).
COLLAPSED_HEIGHT = 54

# Magnetic screen-edge snap radius in pixels (hold Alt while dragging to bypass).
SNAP_THRESHOLD = 14

WINDOW_WIDTH = 364
WINDOW_HEIGHT = 476

MIN_OPACITY = 0.45
MAX_OPACITY = 1.00

DEFAULT_FONT_SIZE = 13
MIN_FONT_SIZE = 10
MAX_FONT_SIZE = 20

AUTOSAVE_DEBOUNCE_MS = 500

HOTKEY = "ctrl+shift+n"
HOTKEY_FALLBACK = "ctrl+alt+n"

# 8 curated designer themes (7 dark + 1 soft daylight theme).
THEMES: Dict[str, Dict[str, object]] = {
    "violet": {
        "label": "Obsidian Violet",
        "mode": "dark",
        "colors": {
            "bg": "#111115",
            "surface": "#1B1B22",
            "surface_card": "#17171D",
            "surface_hover": "#272732",
            "border": "#2A2A35",
            "text": "#F5F5F7",
            "text_muted": "#A1A1B0",
            "text_faint": "#6B6B7B",
            "accent": "#8B5CF6",
            "accent_hover": "#7C3AED",
            "accent_soft": "#3B2273",
            "danger": "#EF4444",
            "danger_hover": "#DC2626",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#22222B",
        },
    },
    "tokyo": {
        "label": "Tokyo Night",
        "mode": "dark",
        "colors": {
            "bg": "#14151F",
            "surface": "#1D1F2E",
            "surface_card": "#191B28",
            "surface_hover": "#292D42",
            "border": "#2C3047",
            "text": "#E2E8F8",
            "text_muted": "#9AA5CE",
            "text_faint": "#565F89",
            "accent": "#7AA2F7",
            "accent_hover": "#5E8BF2",
            "accent_soft": "#283B6B",
            "danger": "#F7768E",
            "danger_hover": "#DB5A73",
            "success": "#9ECE6A",
            "warning": "#E0AF68",
            "code_bg": "#23263A",
        },
    },
    "catppuccin": {
        "label": "Catppuccin",
        "mode": "dark",
        "colors": {
            "bg": "#181825",
            "surface": "#232334",
            "surface_card": "#1E1E2E",
            "surface_hover": "#313244",
            "border": "#36384E",
            "text": "#CDD6F4",
            "text_muted": "#A6ADC8",
            "text_faint": "#6C7086",
            "accent": "#CBA6F7",
            "accent_hover": "#B68CF2",
            "accent_soft": "#4A366B",
            "danger": "#F38BA8",
            "danger_hover": "#DC6B8B",
            "success": "#A6E3A1",
            "warning": "#F9E2AF",
            "code_bg": "#28283B",
        },
    },
    "cyan": {
        "label": "Midnight Cyan",
        "mode": "dark",
        "colors": {
            "bg": "#0C121E",
            "surface": "#151F32",
            "surface_card": "#111A29",
            "surface_hover": "#1F2D45",
            "border": "#24344F",
            "text": "#F1F5F9",
            "text_muted": "#94A3B8",
            "text_faint": "#64748B",
            "accent": "#22D3EE",
            "accent_hover": "#06B6D4",
            "accent_soft": "#12485B",
            "danger": "#F87171",
            "danger_hover": "#DC2626",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#1A253B",
        },
    },
    "rose": {
        "label": "Rosé Pine",
        "mode": "dark",
        "colors": {
            "bg": "#171522",
            "surface": "#232036",
            "surface_card": "#1D1A2C",
            "surface_hover": "#322E4B",
            "border": "#393552",
            "text": "#E0DEF4",
            "text_muted": "#9893B3",
            "text_faint": "#6E6A86",
            "accent": "#EB6F92",
            "accent_hover": "#D9567C",
            "accent_soft": "#59283D",
            "danger": "#EB6F92",
            "danger_hover": "#C84B6E",
            "success": "#9CCFD8",
            "warning": "#F6C177",
            "code_bg": "#27243D",
        },
    },
    "emerald": {
        "label": "Cyber Mint",
        "mode": "dark",
        "colors": {
            "bg": "#0D1412",
            "surface": "#16221E",
            "surface_card": "#121C19",
            "surface_hover": "#21332D",
            "border": "#253A33",
            "text": "#ECFDF5",
            "text_muted": "#9CA8A3",
            "text_faint": "#63736D",
            "accent": "#2DD4BF",
            "accent_hover": "#14B8A6",
            "accent_soft": "#134E4A",
            "danger": "#F87171",
            "danger_hover": "#DC2626",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#1A2924",
        },
    },
    "amber": {
        "label": "Espresso Gold",
        "mode": "dark",
        "colors": {
            "bg": "#15120F",
            "surface": "#211C17",
            "surface_card": "#1C1814",
            "surface_hover": "#312922",
            "border": "#382F27",
            "text": "#FAF7F2",
            "text_muted": "#A89F96",
            "text_faint": "#756C63",
            "accent": "#F59E0B",
            "accent_hover": "#D97706",
            "accent_soft": "#5E3809",
            "danger": "#EF4444",
            "danger_hover": "#DC2626",
            "success": "#4ADE80",
            "warning": "#FBBF24",
            "code_bg": "#27211B",
        },
    },
    "paper": {
        "label": "Soft Paper",
        "mode": "light",
        "colors": {
            "bg": "#F4F3EF",
            "surface": "#E8E6DF",
            "surface_card": "#FFFFFF",
            "surface_hover": "#DDDAD0",
            "border": "#D6D3C9",
            "text": "#18181B",
            "text_muted": "#52525B",
            "text_faint": "#8A8A96",
            "accent": "#6D28D9",
            "accent_hover": "#5B21B6",
            "accent_soft": "#DDD6FE",
            "danger": "#DC2626",
            "danger_hover": "#B91C1C",
            "success": "#059669",
            "warning": "#D97706",
            "code_bg": "#EFECE6",
        },
    },
}

DEFAULT_THEME = "violet"

# Live mutable palette dictionary read across modules.
COLORS: Dict[str, str] = dict(THEMES[DEFAULT_THEME]["colors"])  # type: ignore[arg-type]

FONT_FAMILY = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
FONT_MONO = "Consolas" if os.name == "nt" else "DejaVu Sans Mono"


def resolve_ui_fonts(root: object) -> Tuple[str, str]:
    """Detect modern system fonts (Win11 Segoe UI Variable / Cascadia Code) if present."""
    global FONT_FAMILY, FONT_MONO
    try:
        import tkinter.font as tkfont

        families = set(tkfont.families(root))  # type: ignore[arg-type]
        for candidate in ("Segoe UI Variable Text", "Segoe UI Variable", "Inter", "Segoe UI"):
            if candidate in families:
                FONT_FAMILY = candidate
                break
        for candidate in ("Cascadia Code", "Cascadia Mono", "JetBrains Mono", "Consolas"):
            if candidate in families:
                FONT_MONO = candidate
                break
    except Exception:
        pass
    return FONT_FAMILY, FONT_MONO


def theme_keys() -> List[str]:
    """Return theme identifiers in display order."""
    return list(THEMES.keys())


def theme_label(key: str) -> str:
    entry = THEMES.get(key, THEMES[DEFAULT_THEME])
    return str(entry["label"])


def theme_mode(key: str) -> str:
    entry = THEMES.get(key, THEMES[DEFAULT_THEME])
    return str(entry.get("mode", "dark"))


def theme_preview(key: str) -> Tuple[str, str, str]:
    """Return ``(bg, surface_card, accent)`` for rendering theme swatches."""
    entry = THEMES.get(key, THEMES[DEFAULT_THEME])
    c = entry["colors"]  # type: ignore[index]
    return str(c["bg"]), str(c["surface_card"]), str(c["accent"])


def apply_theme(key: str) -> str:
    """Mutate ``COLORS`` in place to match ``key`` and return the resolved key."""
    resolved = key if key in THEMES else DEFAULT_THEME
    palette = THEMES[resolved]["colors"]
    COLORS.update(palette)  # type: ignore[arg-type]
    return resolved


def size_presets() -> dict:
    return {key: (label, width, height) for key, label, width, height in SIZE_PRESETS}


def size_keys() -> list:
    return [key for key, *_ in SIZE_PRESETS]


def data_dir() -> Path:
    if os.name == "nt":
        base = os.getenv("APPDATA") or os.getenv("LOCALAPPDATA") or str(Path.home())
        folder = Path(base) / "QuickFloatingNotes"
    else:
        base = os.getenv("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        folder = Path(base) / "QuickFloatingNotes"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    except OSError:
        return Path.cwd()


def data_file() -> Path:
    return data_dir() / "notes_data.json"
