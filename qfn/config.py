"""Static configuration: paths, palette, sizes, fonts.

Everything visual lives here so the theme can be changed in one place.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Quick Floating Notes"
APP_VERSION = "1.1.0"

# Selectable window sizes: (key, label, width, height).
# The window keeps its centre when it changes size, so it grows evenly.
SIZE_PRESETS = (
    ("compact", "Compact", 320, 380),
    ("normal", "Normal", 340, 440),
    ("large", "Large", 410, 580),
)
DEFAULT_SIZE = "normal"

# Height of the window when it is collapsed to its header bar ("minimize").
COLLAPSED_HEIGHT = 56

# Kept for older code paths; the presets above drive the real footprint.
WINDOW_WIDTH = 340
WINDOW_HEIGHT = 440

# Opacity range requested: 70 % .. 100 %
MIN_OPACITY = 0.70
MAX_OPACITY = 1.00

# Auto-save pauses long enough to batch fast typing, short enough to never lose work.
AUTOSAVE_DEBOUNCE_MS = 500

# Global show/hide hotkey, plus a fallback if the first one is taken.
HOTKEY = "ctrl+shift+n"
HOTKEY_FALLBACK = "ctrl+alt+n"

# Dark, minimal palette (zinc scale + one accent). The accent doubles as the
# Hyprland-style focus border around the whole window.
COLORS = {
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
}

FONT_FAMILY = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
FONT_MONO = "Consolas" if os.name == "nt" else "DejaVu Sans Mono"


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
