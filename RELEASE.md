# Devshot 1.0 release preparation

## Scope and decisions

Ship the local capture/annotation/copy/save workflow for personal use on Windows
and Linux. Keep the existing separate editor. Use a portable folder rather than
a self-extracting executable; build on each native OS. No AI, cloud, updater,
installer, or autostart changes in v1.

Windows retains Ctrl+Alt+S. Linux uses a desktop custom shortcut invoking
`Devshot --capture`, avoiding privileged keyboard hooks. X11 uses direct primary
monitor capture. Wayland uses the user-approved screenshot portal and the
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
artifacts. A passing headless build does not establish desktop compatibility.

## Verification recorded during preparation

| Environment | Result |
| --- | --- |
| Windows 11, Python 3.13.5, Qt offscreen | 30 regression tests passed; the isolated Linux D-Bus test was skipped |
| Ubuntu 22.04 container, Python 3.10, Qt offscreen | All 31 regression tests passed, including real D-Bus portal request/response serialization |
| Windows portable executable | Native build and packaged offscreen rendering check passed |
| Linux X11 virtual display | First fixture failed to fill the display without a window manager; fixture corrected, rerun pending |
| Linux native portable archive | Pending a running Docker Linux engine or the GitHub Actions build |
| Physical Windows/Linux desktops | Manual acceptance checks below remain pending |

No stable tag or GitHub release has been published. Changes remain uncommitted;
the repository owner will handle the GitHub push.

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
- [ ] Linux laptop: record distribution, desktop, X11/Wayland, and scale.
- [ ] Linux: launch and capture through the configured desktop shortcut without root.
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
let both native CI jobs finish, then tag `v1.0.0` only
after the desktop checks above. Attach the native archives/checksums and these
release notes to a GitHub release. Do not claim untested desktops as supported.

## Deferred

Mixed-monitor selection, text/freehand resize, color/stroke controls, native
Wayland shortcut registration, installer/signing/updater, packaging for other
architectures, and all remote/AI features.
