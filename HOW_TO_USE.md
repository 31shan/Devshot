# Using Devshot 1.0

## Start and capture

Download your installer from [Install and run](README.md#install-and-run).

On Windows, open `Devshot-windows-x64-Setup.msi`. Once Devshot opens, optionally enable
**Start with Windows** and choose **Run in background**. Open **Devshot** from
the Desktop, Start menu, or tray menu to change the setting or uninstall.
Windows may place the tray icon under the arrow near the clock.

On Linux, run `sh ./Devshot-linux-x86_64-Setup.run` from the download
folder. Devshot opens after setup. **Start at login** is off by default.
**Run in background** hides the window. Reopen it from the applications menu,
Desktop shortcut (if supported), or tray. On GNOME, Devshot offers to set up
**Ctrl+Alt+S** on first launch (or click **Set up Ctrl+Alt+S** later). On other
desktops, use **Copy capture shortcut command** and add it in your keyboard settings.
Running a newer installer replaces the installed version.

The portable executable and `python -m devshot` also work without setup.
On Windows press **Ctrl+Alt+S**, click **Take Screenshot**, or single-click the
tray icon. On Linux configure a desktop shortcut for the absolute Devshot
executable path followed by `--capture` (see README).

Only one instance runs per user. Launching again shows its launcher; `--capture`
starts a capture. Repeated capture requests during selection/editing reuse the
active session instead of opening overlapping captures.

To remove the installed app, open Devshot and choose **Uninstall Devshot…**.
The installer removes the program, shortcuts, the optional startup entry, and the
GNOME **Ctrl+Alt+S** shortcut it created. Your screenshots stay on disk.

## Select a region

On Windows and X11, put the pointer on the monitor you want to start from before
using the shortcut. Devshot dims all displays and starts the selection on that
monitor. Drag or hold an arrow to extend the selection onto another display.
Pixels keep their native resolution, and gaps between displays appear transparent.
Drag outside it to draw a new region; drag inside to move it; drag any of eight
handles to resize. The desktop image stays frozen while you choose.

| Keys | Selection action |
| --- | --- |
| Arrow | Expand the corresponding edge by 2 physical pixels. Hold to accelerate to a steady top speed. |
| Two arrows | Expand both corresponding edges |
| Shift+arrow | Shrink the corresponding edge |
| Ctrl+arrow | Move the whole selection |
| Ctrl+Shift+arrow | Shrink at twice the normal step size |
| Enter | Confirm and open the annotation editor |
| Esc or right-click | Cancel capture |

On Wayland, your desktop's screenshot dialog handles permission and selection.
Choose a region/window/screen there if offered. The returned image opens directly
in Devshot's editor, without Devshot's keyboard-selection overlay.

## Annotate

Choose a toolbar button or press **R** rectangle, **C** ellipse, **A** arrow,
**L** line, **F** pen, **T** text, **B** blur, or **H** highlight.
Click-drag to draw shapes, including over existing annotations. A new shape
shows a dashed box: drag its outline to move it, or a handle to resize it,
without changing tools. Press **V** or choose **Select** to show a box around
every annotation and drag any of them. Pen strokes move only with **Select**.
Exports exclude boxes and handles.

Drag handles to resize rectangles, ellipses, arrows, lines, blur, and highlights.
Arrows and lines have one handle at each end. Text and freehand strokes can move but have no resize handles.

For text, press **T** and click, or double-click empty image space. Type a
single-line label and press Enter. Double-click an existing text label to edit
it. Clicking elsewhere commits typing; Escape cancels typing. While typing,
copy and undo shortcuts belong to the text input.

A large capture is shrunk to fit the editor. The label under the image shows
the preview size; click it or press **Ctrl+1** to view actual pixels, and scroll
to move around. Exports always use full resolution.

Use the **Undo** and **Redo** buttons, or **Ctrl+Z** to undo and **Ctrl+Y** or **Ctrl+Shift+Z** to redo. A completed
drag is one change. New changes after undo discard the redo branch. History is
limited to 100 changes and is discarded when the editor closes.

Select an annotation and press **Delete** or **Backspace** to remove it.
**Escape** cancels an active drag or deselects. Press it again to close.
Closing prompts for confirmation if you have unexported annotations.

## Copy and save

| Shortcut / toolbar action | Result |
| --- | --- |
| Enter / Copy+Save | Copy image, save PNG, close |
| Shift+Enter | Copy image and close |
| Ctrl+S / Save | Save PNG and close |
| Ctrl+C / Copy | Copy image and keep editing |
| Ctrl+Shift+C | Save current image if necessary; copy a local Markdown link |

Files go to `Pictures/Devshot` in your home folder, with timestamped names. The
launcher shows the folder; **Change…** picks another one and **Open folder** opens it.
Screenshots from versions before 1.0.1 stay in `~/devshots`.
Exports retain captured physical resolution. A save failure leaves the editor
open and displays an error, so you can still copy your work.

Markdown links reference local files (`file:///...`). To share an image in a
GitHub issue, chat, or another computer, paste/upload the actual image instead.

## Tray and quitting

Closing the launcher hides it when a system tray is available. Use its
right-click menu or the launcher's **Quit** button to exit completely. With no
tray, closing the launcher quits. Capturing from a hidden launcher leaves it
hidden after editing; capturing from a visible launcher restores it.

## Troubleshooting

- **Linux shortcut does nothing:** use the absolute executable path plus
  `--capture`; verify the command in a terminal first. Do not run Devshot as root.
- **Wayland portal unavailable:** install/enable `xdg-desktop-portal` and the
  backend supplied for your GNOME, KDE, or other desktop session.
- **Missing Linux Qt libraries:** see the Debian/Ubuntu runtime packages in README.
- **Clipboard:** keep Devshot running while pasting on Linux; clipboard persistence
  after the owning application exits depends on the desktop clipboard manager.
- **Wrong starting monitor:** move the pointer to the desired display before
  starting capture. On Wayland, choose the monitor in the desktop portal.
