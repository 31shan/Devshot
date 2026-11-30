# Using Devshot 1.0

## Start and capture

On Windows, open the x64 beta MSI. Once Devshot opens, optionally enable
**Start with Windows** and choose **Run in background**. Open **Devshot** from
the Desktop, Start menu, or tray menu to change the setting or uninstall.
Windows may place the tray icon under the arrow near the clock.

On Linux, run `sh ./Devshot-1.0.0-linux-x86_64-Setup.run` from the download
folder. Devshot opens after setup. **Start at login** is off by default.
**Run in background** hides the window. Reopen it from the applications menu,
Desktop shortcut (if supported), or tray. Use **Copy capture shortcut command**
to set up **Ctrl+Alt+S** in your desktop settings.

The portable executable and `python -m devshot` also work without setup.
On Windows press **Ctrl+Alt+S**, click **Take Screenshot**, or single-click the
tray icon. On Linux configure a desktop shortcut for the absolute Devshot
executable path followed by `--capture` (see README).

Only one instance runs per user. Launching again shows its launcher; `--capture`
starts a capture. Repeated capture requests during selection/editing reuse the
active session instead of opening overlapping captures.

To remove the installed app, open Devshot and choose **Uninstall Devshot**.
The installer removes the program, shortcuts, and the optional startup entry.
Your PNG exports under `~/devshots/` stay on disk.

## Select a region

On Windows and X11, a dimmed overlay opens with a centered default selection.
Drag outside it to draw a new region; drag inside to move it; drag any of eight
handles to resize. The desktop image stays frozen while you choose.

| Keys | Selection action |
| --- | --- |
| Arrow | Expand the corresponding edge (5 logical pixels/tick) |
| Two arrows | Expand both corresponding edges |
| Shift+arrow | Shrink the corresponding edge |
| Ctrl+arrow | Move the whole selection |
| Ctrl+Shift+arrow | Shrink faster (20 logical pixels/tick) |
| Enter | Confirm and open the annotation editor |
| Esc | Cancel capture |

On Wayland, your desktop's screenshot dialog handles permission and selection.
Choose a region/window/screen there if offered. The returned image opens directly
in Devshot's editor, without Devshot's keyboard-selection overlay.

## Annotate

Choose a toolbar button or press **R** rectangle, **C** ellipse, **A** arrow,
**L** line, **F** pen, **T** text, **B** blur, or **H** highlight.
Click-drag to draw shapes. Click an annotation once to select it, then drag it
to move. Its selection ring and handles are not included in exports.

Drag handles to resize rectangles, ellipses, arrows, lines, blur, and highlights.
For arrows/lines, left-side handles move the start and right-side handles move
the end. Text and freehand strokes can move but have no resize handles.

For text, press **T** and click, or double-click empty image space. Type a
single-line label and press Enter. Double-click an existing text label to edit
it. Clicking elsewhere commits typing; Escape cancels typing. While typing,
copy and undo shortcuts belong to the text input.

Use **Ctrl+Z** to undo and **Ctrl+Y** or **Ctrl+Shift+Z** to redo. A completed
drag is one change. New changes after undo discard the redo branch. History is
limited to 100 changes and is discarded when the editor closes.

Select an annotation and press **Delete** or **Backspace** to remove it.
**Escape** deselects first; when nothing is selected, it closes without export.

## Copy and save

| Shortcut / toolbar action | Result |
| --- | --- |
| Enter / Copy+Save | Copy image, save PNG, close |
| Shift+Enter | Copy image and close |
| Ctrl+S / Save | Save PNG and close |
| Ctrl+C / Copy | Copy image and keep editing |
| Ctrl+Shift+C | Save current image if necessary; copy a local Markdown link |

Files go to your home directory's `devshots/` folder with timestamped names.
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
- **Wrong monitor:** direct capture currently uses the primary monitor. Wayland
  capture choices are provided by the desktop portal.
