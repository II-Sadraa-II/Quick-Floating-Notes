# Quick Floating Notes

[فارسی (Persian README)](README-FA.md)

A frameless, always-on-top scratchpad for Windows: one sleek dark window with multi-page
Markdown notes, a priority checklist, a `Ctrl+K` command palette, and live accent themes.
Nothing to save: every change is written atomically to disk 500 ms after you stop typing.

```
pip install -r requirements.txt
python run.py
```

Use `launch.bat` (or `pythonw run.py`) for daily use: it starts the app without a console window.

## What it does

| Area | Behaviour |
| --- | --- |
| Window | Frameless dark window (`320x380` to `410x580` presets, plus free corner-grip resize), drag by the header bar with magnetic screen-edge snapping (hold `Alt` to bypass) |
| Size | Header size button (4 dots) steps `Compact` -> `Normal` -> `Large` around its centre; dragging the bottom-right grip sets and remembers any custom size |
| Minimize | Header minimize button (or double-clicking the header) rolls the window up into a 56 px summary bar; click again to expand |
| Motion | One 60 fps tween engine drives every change: fade/slide intro, fade out to tray, animated resize/collapse, sliding tab pill, hover fades, and toast pills |
| Glow & Themes | A 1 px Hyprland-style accent border glows on focus and tints Windows 11 DWM chrome + native drop shadow; click the header swatch (`Ctrl+T`) for the **Theme Studio** with 8 curated themes (`Obsidian Violet`, `Tokyo Night`, `Catppuccin`, `Midnight Cyan`, `Rosé Pine`, `Cyber Mint`, `Espresso Gold`, and light `Soft Paper`) |
| Command Palette | `Ctrl+K` (or `>_` button) opens a Raycast-style quick action bar to jump between notes, switch themes, export Markdown, toggle fonts, or run commands |
| Anti-Aliased Icons | All icons are rendered at 4x supersampling (`4x SSAA`) via Pillow for sharp lines on high-DPI screens, paired with Windows 11 `Segoe UI Variable` & `Cascadia Code` fonts |
| Multi-Note Pages | Note chip strip above the editor: click `+` (`Ctrl+N`) for a new note page, double-click a chip to rename inline, `×` to remove |
| Markdown Editor | Live subtle syntax highlighting (`#` headings, `**bold**`, `*italic*`, `` `code` ``, `~~strike~~`, `> quote`, `- [ ]` checkboxes, `Ctrl+Click` links), smart list continuation on `Enter`, `Ctrl+B`/`Ctrl+I`/`Ctrl+\`` formatting, `Ctrl+Enter` checkbox toggle, `Ctrl+Shift+D` timestamp, `Ctrl+=`/`Ctrl+-` font zoom, and monospace toggle |
| Find & Filter | `Ctrl+F` opens an inline find bar in Notes (with match counter and next/prev) or filters Tasks live |
| Tasks | Type and press `Enter` (prefix `! ` for priority). Star priority, double-click any task to edit inline, filter `All` / `Active` / `Done`, watch the 2 px completion progress bar, and `Clear done` with two-click safety |
| Ghost Mode | `Ctrl+Shift+G` (or tray menu) toggles click-through overlay mode (`WS_EX_TRANSPARENT`) so notes stay visible without intercepting mouse clicks |
| Auto-shade | Optional command-palette toggle to auto-collapse to the header bar on focus loss and expand on focus |
| Auto-save | 500 ms debounce writes atomically to `%APPDATA%\QuickFloatingNotes\notes_data.json` (v1 files migrate automatically into v2) |
| Opacity | Header slider, 45 % to 100 %, so you can read what is behind the window |
| Copy & Export | `Copy` copies the active note or checklist (`[x] item`); Command Palette can export all notes + tasks as clean Markdown |
| Tray & Hotkeys | `Ctrl+Shift+N` (`Ctrl+Alt+N` fallback) toggles the window; tray right-click menu adds Show/Hide, Command Palette, Always on Top, Ghost Mode, Theme switcher, Open Data Folder, and Quit |

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+N` | Global show / hide window |
| `Ctrl+Shift+G` | Global toggle Ghost click-through mode |
| `Ctrl+T` | Open Themes & Appearance Studio |
| `Ctrl+K` | Open Command Palette |
| `Ctrl+F` | Find in note / filter tasks |
| `Ctrl+N` | Create new note page |
| `Ctrl+Tab` | Switch between Notes and Tasks |
| `Ctrl+Shift+P` | Toggle always-on-top pin |
| `Ctrl+B` / `Ctrl+I` / ``Ctrl+` `` | Bold / Italic / Inline code in Notes |
| `Ctrl+Enter` | Toggle `- [ ]` / `- [x]` on current line |
| `Ctrl+Shift+D` | Insert current date & time |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Zoom font size in / out / reset |

## Files

```
run.py                  entry point
requirements.txt        dependencies (customtkinter, pystray, Pillow, keyboard)
launch.bat              starts with pythonw, no console
qfn/config.py           paths, 8 curated themes, size presets, dynamic font resolution
qfn/icons.py            4x-SSAA anti-aliased Pillow vector icon renderer
qfn/anim.py             tween engine: easing curves, colour blend, 60 fps tweens
qfn/storage.py          v2 multi-note & task JSON load/migrate/validate/atomic save + export
qfn/markdown.py         live Markdown tag highlighter, smart list continuation, URL clicks
qfn/app.py              main window: header, note chips, editor, tasks, palette, shortcuts
qfn/tasklist.py         checklist widget with priority stars, inline edit, filters
qfn/widgets.py          vector icon buttons, tooltips, search bar, command palette, toast
qfn/tray.py             dynamic themed tray icon, theme/ghost menus, global hotkeys
qfn/platform_utils.py   multi-monitor bounds, Win11 rounded corners/DWM tint, Ghost mode
tests/test_qfn.py       unit and GUI smoke test suite
```

## Running tests

```
python -m unittest discover -s tests -v
```
