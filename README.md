# Devshot

A keyboard-first screenshot and annotation utility for Windows and Linux.

**Capture -> refine the region -> annotate -> Enter to copy and save.**

## Install and run

[**Download for Windows (x64)**](https://github.com/31shan/Devshot/releases/latest/download/Devshot-windows-x64-Setup.msi) · [**Download for Linux (x86-64)**](https://github.com/31shan/Devshot/releases/latest/download/Devshot-linux-x86_64-Setup.run)

Both installers bundle the runtime and install for your user account.

### Windows

1. Download and double-click `Devshot-windows-x64-Setup.msi` to open setup.
2. In Devshot, choose **Run in background**. Turn on **Start with Windows**
   if you want Devshot to open at sign-in.
3. Press **Ctrl+Alt+S** to capture. Use the Start menu, Desktop, or tray icon to reopen Devshot.

To update, run the newer installer; it replaces the old version.

### Linux

1. Download `Devshot-linux-x86_64-Setup.run`, then run it as your regular user
   (no `sudo`). Either open a terminal in the download folder and run:

   ```sh
   sh ./Devshot-linux-x86_64-Setup.run
   ```

   or, in Files: right-click the file → **Properties** → turn on
   **Executable as Program**, then right-click → **Run as a Program**.
2. Devshot opens. On GNOME (including Ubuntu) it offers to set up **Ctrl+Alt+S**;
   click **Yes**. On other desktops, click **Copy capture shortcut command** and
   paste it into a custom shortcut in your keyboard settings.
3. Press **Ctrl+Alt+S** to capture.

To update, run the newer installer; it replaces the old version in place.

To remove Devshot on either platform, open it and choose **Uninstall Devshot…**.
Your screenshots stay on disk.

## Version 1

- Rectangle, ellipse, arrow, line, smoothed pen, text, blur, and highlight.
- Select, move, resize supported shapes, delete, undo, and redo.
- Double-click text to edit it; double-click empty image space to insert text.
- Copy to clipboard, save full-resolution PNG, and copy a local Markdown link.
- Single running instance, tray access, and keyboard-controlled region selection across monitors on Windows and X11.

## Portable and source builds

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
Pillow, and MSS. Installing from source requires
internet access. Capture and editing run locally.

## Linux setup

On GNOME, the installed app's **Set up Ctrl+Alt+S** button adds the shortcut
for you (it appears under Settings → Keyboard → Custom Shortcuts as
"Devshot capture"; uninstalling removes it). Elsewhere, bind **Ctrl+Alt+S** in
your desktop's custom keyboard-shortcut settings to the absolute executable path
with `--capture`. Examples:

```sh
/home/YOU/.local/share/devshot/Devshot --capture
# For a portable build:
/home/YOU/apps/Devshot/Devshot --capture
# Or, for a source installation:
/home/YOU/DevShot/venv/bin/devshot --capture
```

This starts Devshot if needed or asks the existing instance to capture. It does
not require root or access to raw keyboard devices.

- **X11:** Devshot starts the selection on the monitor under the pointer. Drag
  or hold an arrow key to extend it across displays. The dimmed overlay is drawn
  outside the window manager, so it appears and disappears instantly.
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
| V | Select, move, or resize an annotation |
| R / C / A / L / F / T / B / H | Rectangle / ellipse / arrow / line / pen / text / blur / highlight |
| Ctrl+Z / Ctrl+Y or Ctrl+Shift+Z | Undo / redo (up to 100 completed changes) |
| Ctrl+1 | Toggle fit-to-window / 100% actual pixels |
| Delete / Backspace | Delete selection |
| Esc / right-click (while selecting) | Cancel the capture |
| Esc (in the editor) | Cancel typing or a drag, deselect, or close with a prompt for unexported annotations |
| Ctrl+C | Copy image and keep editing |
| Ctrl+S | Save and close |
| Shift+Enter | Copy and close |
| Enter | Copy, save, and close |
| Ctrl+Shift+C | Save current image if needed and copy a local Markdown link |

PNG files go to `Pictures/Devshot/YYYY-MM-DD_HH-MM-SS_microseconds.png` in your
home folder (`~/Pictures/Devshot` on Linux, `%USERPROFILE%\Pictures\Devshot` on
Windows). Use **Change…** in the launcher to pick another folder and **Open folder**
to browse them. Screenshots saved by earlier versions stay in `~/devshots`. A local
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

On Windows and X11, the pointer determines the starting monitor. A selection
can span connected displays, and any space between displays is transparent in the PNG.
Text is single-line and movable but has no resize handles; pen strokes cannot
be resized. Color and stroke settings are fixed. There is no AI, cloud upload,
or automatic updater. Linux Wayland behavior depends
on its screenshot portal. Review exported images before sharing sensitive content.
