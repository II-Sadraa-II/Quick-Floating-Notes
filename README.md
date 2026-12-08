# Quick Floating Notes

A frameless, always-on-top scratchpad for Windows: one small dark window with free-form
notes and a daily checklist. Nothing to save: every change is written to disk 500 ms after
you stop typing.

```
pip install customtkinter pystray pillow keyboard
python run.py
```

Use `launch.bat` (or `pythonw run.py`) for daily use: it starts the app without a console window.

## What it does

| Area | Behaviour |
| --- | --- |
| Window | 320 x 380 to 410 x 580, frameless, dark (`#18181B` / `#27272A` / `#3F3F46`), drag it by the header bar |
| Size | Header size button (4 dots) steps `Compact` (320 x 380) -> `Normal` (340 x 440) -> `Large` (410 x 580); the window grows around its centre and the choice is remembered |
| Minimize | Header minimize button rolls the window up to its 56 px header bar; the same button (now a chevron) expands it again |
| Motion | One tween engine drives every change: fade and slide in at start, fade out to the tray, animated size changes and collapse, a sliding tab pill, fading hover states and a toast that slides up |
| Glow | A 1 px border around the window turns violet while the window has focus and stays dim violet while pinned, in the spirit of a tiling compositor |
| Pin | Header pin button toggles always-on-top; it turns violet while pinned |
| Tabs | `Notes` (free-form editor) and `Tasks` (checklist) |
| Tasks | Type and press Enter. Click the box to complete (struck through and dimmed), the trash icon deletes one line, `Clear done` removes finished ones after a second confirming click |
| Auto-save | A 500 ms debounce writes atomically to `%APPDATA%\QuickFloatingNotes\notes_data.json`; state loads on startup |
| Opacity | Header slider, 70 % to 100 %, so you can read what is behind the window |
| Copy | `Copy` puts the note (or the task list as `[x] item` lines) on the clipboard and shows `Copied!` |
| Tray | The close button hides to the notification area; right-click the tray icon for Show/hide, Always on top and Quit |
| Hotkey | `Ctrl+Shift+N` shows or hides the window from anywhere in Windows |

State carried across restarts: the note text, all tasks, the active tab, the pin state, the
opacity, the window size preset and the window position.

## Files

```
run.py                  entry point (also holds the install/run instructions)
requirements.txt        pinned dependencies
launch.bat              starts it with pythonw, no console
qfn/config.py           paths, palette, size presets, hotkey names
qfn/anim.py             tween engine: easing curves, colour blend, 60 fps tweens
qfn/storage.py          JSON load/validate/atomic save with debounce
qfn/app.py              the window: header, tabs, notes editor, footers, motion
qfn/tasklist.py         the checklist widget (rows fade in)
qfn/widgets.py          icon buttons (vector, no image assets), confirm button, toast
qfn/tray.py             tray icon and global hotkey
qfn/platform_utils.py   Windows-only niceties (rounded corners), all best-effort
```

## Error handling

- **Missing file**: first run starts with an empty note; the file is created on the first save.
- **Corrupted file**: the unreadable file is renamed to `notes_data.damaged-<timestamp>.json`
  and the app starts empty instead of overwriting it. A toast tells you the backup name.
- **Odd values in the file** (wrong types, an unknown tab, an opacity of `"high"`): each field is
  cleaned individually, so one bad field never discards the rest.
- **Write failure** (disk full, read-only profile): the footer shows `Not saved` in red and the
  error is printed; the app keeps running so you can copy your text out.
- **Hotkey taken**: it tries `Ctrl+Alt+N` next, and tells you which one it registered. If neither
  works, the tray icon is still there.
- **No tray icon** (missing `pystray`/`Pillow`): the close button quits the app rather than hiding
  a window you could never get back.

## Notes and limits

- Animations are short Tk ``after`` tweens, not a compositor: the window resize is real, so a
  very slow machine may show a few dropped frames while it grows. The result is still smooth
  because every frame is time-based, not step-based.
- The accent border is a 1 px strip of colour, not a blur; Tk cannot blur what is behind a window.
- The window is `overrideredirect`, so it has no taskbar entry by design. Always reach it through
  the tray icon or the hotkey; if both are unavailable the app quits instead of hiding.
- Rounded corners rely on the Windows 11 DWM corner preference. On Windows 10, or if your build
  ignores it for borderless windows, the window is a clean square.
- `keyboard` installs a low-level keyboard hook. It needs no admin rights to read your keys, but
  it cannot receive the hotkey while an elevated app has focus. Windows may also block it when
  another program owns the same combination.
- Text is plain: no Markdown rendering, no sync, no multiple notes. Storage is one local JSON file
  you can read, back up or edit.
