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

For the Windows x64 beta, open `Devshot-1.0.0-windows-x64-Setup.msi`.
Setup bundles the runtime, installs for your Windows account, and opens Devshot.
Select **Start with Windows** if you want it to launch when you sign in, then
choose **Run in background**. Devshot stays near the clock and **Ctrl+Alt+S**
starts a capture. The Desktop or Start menu shortcut reopens the controls.
**Uninstall Devshot** removes the installation and shortcuts and keeps your PNGs.

For the Linux x86-64 beta, download `Devshot-1.0.0-linux-x86_64-Setup.run`
from the **devshot-Linux** build artifact in GitHub Actions. Run it once from
the download folder as your regular desktop user:

```sh
sh ./Devshot-1.0.0-linux-x86_64-Setup.run
```

Setup bundles Python and installs for your user. It adds Devshot to your
applications menu and creates a Desktop shortcut if you have a Desktop folder.
Choose **Start at login** if you want it to start automatically, then select
**Run in background**. To remove it, reopen Devshot and choose
**Uninstall Devshot**. Your PNG exports stay on disk.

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
absolute executable path with `--capture`. The installed app's **Copy capture
shortcut command** button copies the correct command for you. Examples:

```sh
/home/YOU/.local/share/devshot/Devshot --capture
# For a portable build:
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
- **No tray:** use your applications menu to reopen Devshot. Installed builds
  can still run in the background. Open the launcher and close it to quit, or
  invoke the executable with `--quit` when no capture is open.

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
under `release/`. Windows x64 also builds an MSI, and Linux builds a
self-extracting `-Setup.run` file. GitHub Actions tests installation and
uninstall on both platforms. These checks do not verify real-desktop permissions,
clipboard pasting,
or global shortcuts.

See [HOW_TO_USE.md](HOW_TO_USE.md), [RELEASE.md](RELEASE.md), and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Current limits

Direct capture supports the primary monitor; mixed-monitor selection is deferred.
Text is single-line and movable but has no resize handles; pen strokes cannot
be resized. Color and stroke settings are fixed. There is no AI, cloud upload,
or automatic updater. Linux Wayland behavior depends
on its screenshot portal. Review exported images before sharing sensitive content.
