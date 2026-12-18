# Devshot 1.0 release preparation

## Scope and decisions

Ship the local capture/annotation/copy/save workflow for personal use on Windows
and Linux. Keep the existing separate editor and build on each native OS.
For the Windows x64 beta, offer a per-user MSI alongside the portable build.
The MSI adds Desktop and Start menu shortcuts and opens the management window
after an interactive install. Start with Windows is opt-in.
Linux x86-64 uses a self-extracting setup run as the current user. It adds an
application-menu entry and optional Desktop shortcut. Starting at sign-in is
off by default and the desktop owns the global capture shortcut.

Windows registers Ctrl+Alt+S with RegisterHotKey (no keyboard hook; if another
app owns the keys, Devshot says so). Linux uses a desktop custom shortcut invoking
`Devshot --capture`, which Devshot creates on GNOME after asking. A newer installer
replaces the installed version on both platforms (MSI major upgrade; Linux in-place swap).
Bump `devshot/__init__.py` and `pyproject.toml` before tagging; CI rejects a tag that
does not match `devshot.__version__`. Windows and X11
start selection under the pointer and support regions spanning displays. Wayland uses the screenshot portal and the
desktop's selection UI. Portal availability and options vary by desktop.

## Changes from the prototype

- Endpoint resizing uses the original geometry rather than accumulating deltas.
- Capture requests are serialized; editor closure releases the session.
- Capture failures restore the launcher and controls.
- PNG writes are atomic, checked for failure, and use collision-resistant names.
- Markdown export belongs to the current image and refreshes after annotations.
- Undo/redo covers creation, text editing, movement, resizing, and deletion.
- Existing text can be edited; Escape cancels inline typing without extra presses.
- Overlay repeat/focus handling no longer leaves held-key timers running.
- Native builds, pinned dependencies, automated regression tests, and CI added.

## Build and check

```sh
python -m pip install . -r requirements-build.txt
python -B -m unittest discover -s tests -v
python scripts/build_release.py
```

The build performs an offscreen rendering smoke check and generates archives and
SHA-256 checksums in `release/`. The workflow uploads native Windows and Linux
artifacts. On Windows x64 it also builds a standalone MSI and checksum. Use
`python scripts/build_windows_installer.py` to rebuild the MSI from an existing
Windows bundle in `dist/Devshot/`. The Linux job packages its native tarball
into `Devshot-1.0.0-linux-x86_64-Setup.run` and tests setup and removal in an
isolated home directory. A passing headless build does not establish desktop
compatibility.

## Verification recorded during preparation

| Environment | Result |
| --- | --- |
| Windows 11, Python 3.13.5, Qt offscreen | 30 regression tests passed; the isolated Linux D-Bus test was skipped |
| Ubuntu 22.04 container, Python 3.10, Qt offscreen | All 31 regression tests passed, including real D-Bus portal request/response serialization |
| Windows portable executable | Native build and packaged offscreen rendering check passed |
| Linux X11 virtual display | First fixture failed to fill the display without a window manager; fixture corrected, rerun pending |
| Linux native portable archive and installer | Pending a running Docker Linux engine or the GitHub Actions build |
| Physical Windows/Linux desktops | Manual acceptance checks below remain pending |

Public release publication follows the desktop checks below.

To repeat the complete Linux checks locally with Docker Desktop's Linux engine:

```sh
docker build --tag devshot-v1-linux-check --file scripts/Dockerfile.linux .
```

This creates a native Ubuntu-based build inside the image. To copy its archives
out after a successful build:

```sh
docker create --name devshot-v1-export devshot-v1-linux-check
docker cp devshot-v1-export:/app/release/. release/
docker rm devshot-v1-export
```

## Desktop acceptance checks before tagging v1.0.0

Record OS, desktop/session, monitor scaling, result, and any error for each run.

- [ ] Windows: capture from another app with Ctrl+Alt+S; confirm focus and clipboard paste.
- [ ] Windows: 100% and fractional scaling; selection matches saved physical pixels.
- [ ] Windows/X11: capture from each display, including a secondary display
      with a different scale or negative origin. Confirm the editor opens on
      the captured display and the exported region matches the selection.
- [ ] Windows/X11: hold an arrow until the selection crosses a monitor edge,
      then export one PNG. Check that the ramp resets after releasing the key
      and that the two displays meet at the expected pixel boundary.
- [ ] Windows MSI: install in a standard account without Python, open from
      both shortcuts, enter background mode, and capture while tray-only.
- [ ] Windows MSI: test startup off and on across sign-in, then uninstall
      while the tray app is running and verify that saved PNGs remain.
- [ ] Linux laptop: record distribution, desktop, X11/Wayland, and scale.
- [ ] Linux: launch and capture through the configured desktop shortcut without root.
- [ ] Linux setup: install without Python, verify tray or app-menu recovery,
      test startup off and on across sign-in, and uninstall without removing PNGs.
- [ ] Wayland (if used): permission, successful capture, cancellation, and retry.
- [ ] Place, move, resize, delete, undo/redo, and edit text; export matches preview.
- [ ] Copy/save/Markdown produce the current image; clipboard paste works in another app.
- [ ] Save failure keeps work open; rapid capture requests do not stack windows.
- [ ] Close editor, capture again, hide launcher, capture again, then quit via tray.
- [ ] Extract the portable archive on a machine without the project's Python environment.

## GitHub publication

The owner will configure the remote and push. Choose repository visibility and
the application source license before public distribution. Keep personal
screenshots and virtual environments out of commits. Push the reviewed source,
let both native CI jobs finish, then push a stable version tag such as `v1.0.0`
after the desktop checks above. The tag must match the version in the app.
The tag workflow publishes both tested installers and their SHA-256 checksums
to GitHub Releases. The README downloads use stable asset names. Put the updated
README on the default branch so visitors see those links on the repository page.

## Deferred

Text/freehand resize, color/stroke controls, native
Wayland shortcut registration, signing/updater, packaging for other
architectures, and all remote/AI features.
