#!/usr/bin/env python3
"""Quick Floating Notes - a tiny always-on-top scratchpad for Windows.

1) Install the dependencies (once, in this folder):

        pip install customtkinter pystray pillow keyboard

2) Start it:

        python run.py      # console stays open, handy while trying it out
        pythonw run.py     # no console window, use this for daily use

Hotkey: Ctrl+Shift+N shows or hides the window (Ctrl+Alt+N if that one is taken).
The saved state lives in %APPDATA%\\QuickFloatingNotes\\notes_data.json
"""

from qfn.app import main

if __name__ == "__main__":
    main()
