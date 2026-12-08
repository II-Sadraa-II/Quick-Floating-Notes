"""Static configuration: paths, themes, sizes, fonts, keybindings.

Everything visual lives here so themes and presets can be tuned in one place.
``COLORS`` is mutated in place by :func:`apply_theme` so live theme switching
works without restarting the app.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

APP_NAME = "Quick Floating Notes"
APP_VERSION = "2.0.0"

# Selectable window sizes: (key, label, width, height).
# The window keeps its centre when cycling presets, so it grows evenly.
SIZE_PRESETS: Tuple[Tuple[str, str, int, int], ...] = (
    ("compact", "Compact", 320, 380),
    ("normal", "Normal", 340, 440),
    ("large", "Large", 410, 580),
)
DEFAULT_SIZE = "normal"

# Freeform corner/edge resize limits.
MIN_WINDOW_WIDTH = 300
MIN_WINDOW_HEIGHT = 280
MAX_WINDOW_WIDTH = 960
MAX_WINDOW_HEIGHT = 960

# Height of the window when collapsed to its header bar ("shade" / minimize).
COLLAPSED_HEIGHT = 56

# Magnetic screen-edge snap radius in pixels (hold Alt while dragging to bypass).
SNAP_THRESHOLD = 14

# Kept for older code paths; the presets above drive the preset footprint.
WINDOW_WIDTH = 340
WINDOW_HEIGHT = 440

# Opacity range: 45 % .. 100 % (wide enough for Ghost / overlay reading).
MIN_OPACITY = 0.45
MAX_OPACITY = 1.00

# Supported editor font sizes (Ctrl+= / Ctrl+-).
DEFAULT_FONT_SIZE = 13
MIN_FONT_SIZE = 10
MAX_FONT_SIZE = 20

# Auto-save pauses long enough to batch fast typing, short enough to never lose work.
AUTOSAVE_DEBOUNCE_MS = 500

# Global show/hide hotkey, plus a fallback if the first one is taken.
HOTKEY = "ctrl+shift+n"
HOTKEY_FALLBACK = "ctrl+alt+n"

# Curated dark themes. "violet" preserves the original zinc + violet signature.
THEMES: Dict[str, Dict[str, object]] = {
    "violet": {
        "label": "Hypr Violet",
        "colors": {
            "bg": "#18181B",
            "surface": "#27272A",
            "surface_hover": "#3F3F46",
            "border": "#3F3F46",
            "text": "#FAFAFA",
            "text_muted": "#A1A1AA",
            "text_faint": "#71717A",
            "accent": "#8B5CF6",
            "accent_hover": "#7C3AED",
            "accent_soft": "#4C1D95",
            "danger": "#DC2626",
            "danger_hover": "#B91C1C",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#232329",
        },
    },
    "cyan": {
        "label": "Cyber Cyan",
        "colors": {
            "bg": "#0F172A",
            "surface": "#1E293B",
            "surface_hover": "#334155",
            "border": "#334155",
            "text": "#F8FAFC",
            "text_muted": "#94A3B8",
            "text_faint": "#64748B",
            "accent": "#22D3EE",
            "accent_hover": "#06B6D4",
            "accent_soft": "#164E63",
            "danger": "#EF4444",
            "danger_hover": "#DC2626",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#172033",
        },
    },
    "rose": {
        "label": "Rosé Pine",
        "colors": {
            "bg": "#191724",
            "surface": "#26233A",
            "surface_hover": "#393552",
            "border": "#403D52",
            "text": "#E0DEF4",
            "text_muted": "#908CAA",
            "text_faint": "#6E6A86",
            "accent": "#EB6F92",
            "accent_hover": "#D9567C",
            "accent_soft": "#5E2A3E",
            "danger": "#EB6F92",
            "danger_hover": "#C84B6E",
            "success": "#9CCFD8",
            "warning": "#F6C177",
            "code_bg": "#211E30",
        },
    },
    "emerald": {
        "label": "Emerald",
        "colors": {
            "bg": "#101714",
            "surface": "#1A2520",
            "surface_hover": "#283931",
            "border": "#2C3E35",
            "text": "#ECFDF5",
            "text_muted": "#9CA3AF",
            "text_faint": "#6B7280",
            "accent": "#34D399",
            "accent_hover": "#10B981",
            "accent_soft": "#064E3B",
            "danger": "#F87171",
            "danger_hover": "#DC2626",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#16201C",
        },
    },
    "amber": {
        "label": "Amber Gold",
        "colors": {
            "bg": "#181512",
            "surface": "#26211B",
            "surface_hover": "#3B332A",
            "border": "#3E352B",
            "text": "#FAFAF9",
            "text_muted": "#A8A29E",
            "text_faint": "#78716C",
            "accent": "#F59E0B",
            "accent_hover": "#D97706",
            "accent_soft": "#78350F",
            "danger": "#EF4444",
            "danger_hover": "#DC2626",
            "success": "#4ADE80",
            "warning": "#FBBF24",
            "code_bg": "#211C17",
        },
    },
    "oled": {
        "label": "OLED Pitch",
        "colors": {
            "bg": "#09090B",
            "surface": "#18181B",
            "surface_hover": "#27272A",
            "border": "#27272A",
            "text": "#FAFAFA",
            "text_muted": "#A1A1AA",
            "text_faint": "#52525B",
            "accent": "#A855F7",
            "accent_hover": "#9333EA",
            "accent_soft": "#3B0764",
            "danger": "#EF4444",
            "danger_hover": "#B91C1C",
            "success": "#34D399",
            "warning": "#FBBF24",
            "code_bg": "#121216",
        },
    },
}

DEFAULT_THEME = "violet"

# Live mutable palette dictionary read across modules.
COLORS: Dict[str, str] = dict(THEMES[DEFAULT_THEME]["colors"])  # type: ignore[arg-type]

FONT_FAMILY = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
FONT_MONO = "Consolas" if os.name == "nt" else "DejaVu Sans Mono"


def theme_keys() -> List[str]:
    """Return theme identifiers in display order."""
    return list(THEMES.keys())


def theme_label(key: str) -> str:
    """Human-readable label for a theme key."""
    entry = THEMES.get(key, THEMES[DEFAULT_THEME])
    return str(entry["label"])


def apply_theme(key: str) -> str:
    """Mutate ``COLORS`` in place to match ``key`` and return the resolved key."""
    resolved = key if key in THEMES else DEFAULT_THEME
    palette = THEMES[resolved]["colors"]
    COLORS.update(palette)  # type: ignore[arg-type]
    return resolved


def size_presets() -> dict:
    """Return ``{key: (label, width, height)}`` for quick lookups."""
    return {key: (label, width, height) for key, label, width, height in SIZE_PRESETS}


def size_keys() -> list:
    """Preset keys in cycle order."""
    return [key for key, *_ in SIZE_PRESETS]


def data_dir() -> Path:
    """Return the folder where the JSON state file lives.

    Windows: %APPDATA%\\QuickFloatingNotes
    Other:   ~/.local/share/QuickFloatingNotes
    Falls back to the current working directory if the folder cannot be created,
    so the app still starts on a locked-down machine.
    """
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
    """Path of the auto-saved state file."""
    return data_dir() / "notes_data.json"
