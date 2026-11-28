# Devshot

A keyboard-first screenshot and annotation utility for Windows and Linux.

**Capture -> refine the region -> annotate -> Enter to copy and save.**

## Version 1

- Rectangle, ellipse, arrow, line, smoothed pen, text, blur, and highlight.
- Select, move, resize supported shapes, delete, undo, and redo.
- Double-click text to edit it; double-click empty image space to insert text.
- Copy to clipboard, save full-resolution PNG, and copy a local Markdown link.
- Single running instance, tray access, and keyboard-controlled region selection.
- Windows hotkey: **Ctrl+Alt+S**. Linux uses a desktop shortcut running `devshot --capture`.

## Install and run

Portable builds contain Python and dependencies. Extract the entire archive and
run `Devshot.exe` (Windows) or `./Devshot` (Linux); keep `_internal/` beside it.
Linux binaries must be built on Linux. The release workflow targets x86-64 Ubuntu
22.04 or newer and Windows; desktop compatibility still requires the checks in
[RELEASE.md](RELEASE.md).

To run from source, use Python 3.10 or newer:

```powershell
# Windows PowerShell, from the project root
python -m venv venv
.\venv\Scripts\python -m pip install .
.\venv\Scripts\python -m devshot
```

```sh
# Linux, from the project root
python3 -m venv venv
./venv/bin/python -m pip install .
./venv/bin/devshot
```

Dependencies are pinned in `pyproject.toml` and `requirements.txt`: PySide6 Essentials,
Pillow, MSS, and `keyboard` on Windows only. Installation requires internet access;
normal capture and editing run locally without an account or uploads.

## Linux setup

In your desktop's custom keyboard-shortcut settings, bind **Ctrl+Alt+S** to the
absolute executable path with `--capture`, for example:

```sh
/home/YOU/apps/Devshot/Devshot --capture
# Or, for a source installation:
/home/YOU/DevShot/venv/bin/devshot --capture
```

This starts Devshot if needed or asks the existing instance to capture. It does
not require root or access to raw keyboard devices.

- **X11:** Devshot captures the primary monitor and displays its selection overlay.
- **Wayland:** Devshot requests the desktop screenshot portal. Your desktop owns
  permissions and region/window selection; its options vary by portal backend.
  Install `xdg-desktop-portal` and your desktop's matching backend if unavailable.
  Devshot then opens the returned image in its annotation editor.
- **No tray:** keep the launcher available; closing it quits the app.

Debian/Ubuntu may also need desktop libraries:

```sh
sudo apt install python3-venv libglib2.0-0 libegl1 libopengl0 libxkbcommon0 libxcb-cursor0
# For a minimal X11 installation, also install:
sudo apt install libxkbcommon-x11-0 libfontconfig1 libxrender1 libxcb-icccm4 \
  libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xinerama0 libxcb-xkb1 \
  libxcb-shape0 libxi6
```

## Shortcuts and output

| Shortcut | Action |
| --- | --- |
| R / C / A / L / F / T / B / H | Rectangle / ellipse / arrow / line / pen / text / blur / highlight |
| Ctrl+Z / Ctrl+Y or Ctrl+Shift+Z | Undo / redo (up to 100 completed changes) |
| Delete / Backspace | Delete selection |
| Esc | Deselect, then close; cancels inline typing |
| Ctrl+C | Copy image and keep editing |
| Ctrl+S | Save and close |
| Shift+Enter | Copy and close |
| Enter | Copy, save, and close |
| Ctrl+Shift+C | Save current image if needed and copy a local Markdown link |

PNG files go to `~/devshots/YYYY-MM-DD_HH-MM-SS_microseconds.png`. A local
Markdown link does not upload the image or make it accessible to other people.

## Development and builds

```sh
python -B -m unittest discover -s tests -v
python -m pip install -r requirements-build.txt
python scripts/build_release.py
```

Tests run Qt offscreen. The build script creates a portable native bundle,
performs a headless rendering check, and writes an archive plus SHA-256 checksum
under `release/`. GitHub Actions repeats testing and packaging on Windows and
Linux. These checks do not verify desktop permissions, real clipboard pasting,
or global shortcuts.

See [HOW_TO_USE.md](HOW_TO_USE.md), [RELEASE.md](RELEASE.md), and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Current limits

Direct capture supports the primary monitor; mixed-monitor selection is deferred.
Text is single-line and movable but has no resize handles; pen strokes cannot
be resized. Color and stroke settings are fixed. There is no AI, cloud upload,
installer, autostart setup, or automatic updater. Linux Wayland behavior depends
on its screenshot portal. Review exported images before sharing sensitive content.
