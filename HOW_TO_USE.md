# Devshot — How to Use

> **Quick motto:** `Hotkey → select → annotate → Enter` and you're done.

---

## Table of Contents

1. [Starting Devshot](#1-starting-devshot)
2. [Taking a Screenshot](#2-taking-a-screenshot)
3. [Selecting a Region](#3-selecting-a-region)
4. [Annotation Editor — Overview](#4-annotation-editor--overview)~
5. [Drawing Tools](#5-drawing-tools)
6. [Selecting, Moving, Resizing & Deleting Objects](#6-selecting-moving-resizing--deleting-objects)
7. [Saving & Copying](#7-saving--copying)
8. [System Tray](#8-system-tray)
9. [Quick-Reference — All Shortcuts](#9-quick-reference--all-shortcuts)

---

## 1. Starting Devshot

```powershell
# From the project root, with the venv active
venv/Scripts/Activate.ps1
python -m devshot

# or
# .\venv\Scripts\python -m devshot
```

A small **launcher window** appears. You can close it — the app stays alive in the **system tray** (bottom-right of the taskbar). To quit completely, right-click the tray icon → **Quit Devshot**.

---

## 2. Taking a Screenshot

You can trigger a screenshot three ways:

| Method | How |
|---|---|
| **Global hotkey** | `Ctrl + Alt + S` — works from *any* app, even while Devshot is hidden |
| **Tray icon** | Single-click the crimson dot in the system tray |
| **Launcher button** | Click **Take Screenshot** in the launcher window |

After triggering, the launcher hides itself for ~150 ms so it does not appear in the capture.

---

## 3. Selecting a Region

A **full-screen dimmed overlay** appears over your desktop with a **default selection already placed** at the centre (40% of screen size). You can refine it with the mouse or entirely with the keyboard.

### Draw a new selection (mouse)
Click and drag anywhere to draw a rectangle. A live **W × H** dimension label floats above the selection.

### Resize the selection (mouse)
Eight **resize handles** (corners + midpoints) appear on the selection border. Drag any handle to resize.

| Handle | Cursor |
|---|---|
| Corners (TL, TR, BL, BR) | Diagonal resize arrow |
| Midpoints (TC, BC, ML, MR) | Vertical / horizontal resize arrow |

### Move the selection (mouse)
Click and drag **inside** the selected area (not on a handle) to reposition it.

### Start a new selection (mouse)
Click and drag **outside** the selected area to discard the current one and start fresh.

### Keyboard-only controls

No mouse needed — use arrow keys to resize and move the selection:

| Keys held | Action |
|---|---|
| `←` | Expand left edge leftward |
| `→` | Expand right edge rightward |
| `↑` | Expand top edge upward |
| `↓` | Expand bottom edge downward |
| `↑` + `←` | Move top-left corner diagonally |
| `↑` + `→` | Move top-right corner diagonally |
| `↓` + `←` | Move bottom-left corner diagonally |
| `↓` + `→` | Move bottom-right corner diagonally |
| `Shift` + arrow | **Shrink** that edge inward (`Shift`+`↑`+`←` shrinks the top-left corner) |
| `Ctrl` + arrow | Move the **whole box** in that direction |
| `Ctrl` + `Shift` + arrow | **Fast shrink** (20 px per tick instead of 5) |

> Hold keys for smooth continuous movement. Expanding stops at the screen edge. Shrinking stops at a 20 px minimum.

### Confirm or cancel

| Key | Action |
|---|---|
| `Enter` | Confirm — open the annotation editor |
| `Esc` | Cancel — close the overlay, return to launcher |

---

## 4. Annotation Editor — Overview

After confirming a selection the **Annotation Editor** opens maximised. It contains:

- **Canvas** — your screenshot centred on a dark background, with an annotation layer on top.
- **Toolbar** — a pill bar at the bottom with 8 tool buttons on the left and 3 output buttons on the right.

Click any toolbar button or press its shortcut key to switch tools. The active tool name appears on the left of the toolbar.

> All annotation geometry is stored in *image-pixel* space, so the final export is always at the full captured resolution regardless of how the editor scales the view.

---

## 5. Drawing Tools

### Rectangle — `R`

Draw a hollow rectangle to call out a UI element.

1. Press `R` (or click the Rectangle button in the toolbar).
2. Click and drag on the screenshot.
3. Release — the rectangle is placed and auto-selected.

---

### Circle / Ellipse — `C`

Draw an ellipse (drag equally in both axes for a perfect circle).

1. Press `C`.
2. Click and drag to define the bounding box of the ellipse.
3. Release to commit.

---

### Arrow — `A`

Draw a directed arrow pointing to something important.

1. Press `A`.
2. Click where you want the **tail** of the arrow.
3. Drag to where you want the **arrowhead** to point.
4. Release — a filled triangular arrowhead is drawn at the tip (no circle dot).

---

### Line — `L`

Draw a plain straight line (no arrowhead).

1. Press `L`.
2. Click the start point, drag to the end, release.

---

### Freehand Pen — `F`

Draw freely — great for circling things or scribbling callouts. Strokes are smoothed automatically using Bezier curves.

1. Press `F`.
2. Click and hold, drag to draw. Release when done.

> Freehand strokes commit even if very small (unlike other shapes which need a minimum 4 px drag).

---

### Text — `T`

Add a bold text label anywhere on the screenshot.

**Method 1 — press T then click:**
1. Press `T`.
2. Click on an **empty area** of the image (clicking an existing annotation selects it instead).
3. A dark input box appears above the click point — type your label.
4. Press `Enter` to commit. The text appears in crimson with a drop shadow.

**Method 2 — double-click (fastest):**
1. Double-click on an empty area of the image (no need to press `T` first).
2. Type and press `Enter`.

> While the text input is open, `Enter` commits the text — it does **not** save/close the editor.
> Clicking elsewhere also commits any typed text. An **empty** input is discarded (no text object placed).
> After placement the text is auto-selected — click it again and drag to move it.

---

### Blur — `B`

Pixelate / blur a rectangular area to hide sensitive information (API keys, emails, passwords, URLs, tokens).

1. Press `B`.
2. Click and drag over the area you want to redact.
3. Release — the region is blurred. What you see is what you get in the export.

> You can move a blur region after placing it: click to select, then click and drag again.

---

### Highlight — `H`

Draw a semi-transparent amber overlay to emphasise a UI area.

1. Press `H`.
2. Click and drag over the region to highlight.
3. Release — a warm amber translucent rectangle appears.

---

## 6. Selecting, Moving, Resizing & Deleting Objects

### Select an object
Click any annotation (rectangle, circle, arrow, text, blur, highlight). A **blue dashed selection ring** appears around it.

### Resize an object
When an object is selected, **8 small blue square handles** appear on its corners and edge midpoints.

| Handle position | Cursor | What it does |
|---|---|---|
| Corners (TL, TR, BL, BR) | Diagonal arrow | Resize both axes |
| Edge midpoints (TC, BC) | Vertical arrow | Resize height only |
| Edge midpoints (ML, MR) | Horizontal arrow | Resize width only |

1. Click the object once to select it.
2. Hover over a handle — the cursor changes to a resize arrow.
3. Drag the handle to resize.

> **Arrow & Line:** handles on the left side move the tail/start point; handles on the right side move the head/end point.
> **Freehand & Text:** these objects show no resize handles — they can be moved but not resized.
> **Blur regions:** re-bake the blur from the original screenshot when resized, so the blur always covers the correct underlying content.

### Move an object
1. Click the object once to **select** it (blue ring appears).
2. Click on it **a second time and drag** to move it.

> The two-click design is intentional — single click selects, second click+drag moves. This prevents accidental nudges.

### Delete an object
Select the object, then press `Delete` or `Backspace`.

### Deselect
Press `Esc` when an object is selected. This deselects without closing the editor.

### Double-Esc to close
Press `Esc` a second time (when nothing is selected) — the editor closes **without** saving or copying.

---

## 7. Saving & Copying

Once you are done annotating, use the **toolbar buttons** on the right or the **keyboard shortcuts**:

| Button | Shortcut | Action |
|---|---|---|
| **Clipboard Copy** | `Ctrl + C` | Copy to clipboard — **editor stays open** so you can keep annotating |
| **Save** | `Ctrl + S` | Save to file + Close (no clipboard) |
| **Copy+Save** | `Enter` | Copy to clipboard + Save to file + Close |
| *(none)* | `Shift + Enter` | Copy to clipboard + Close (no file save) |
| *(none)* | `Ctrl + Shift + C` | Copy a **Markdown image link** to clipboard (see below) |
| *(none)* | `Esc` (nothing selected) | Close without copying or saving |

> **Toast notification:** after every copy or save action a small `✔ ...` banner flashes briefly at the top of the editor confirming what happened, then auto-hides. No need to wonder if it worked.

### Where files are saved

```
~/devshots/YYYY-MM-DD_HH-MM-SS.png
```

Example on Windows: `C:\Users\yourname\devshots\2026-09-27_15-30-00.png`

Files are **lossless PNG at full physical resolution** (HiDPI-aware — always sharp).

### Markdown image link — `Ctrl + Shift + C`

Presses `Ctrl+Shift+C` to copy a ready-to-paste Markdown snippet:

```md
![screenshot](/home/user/devshots/2026-09-27_15-30-00.png)
```

Useful for:
- GitHub issues and pull request comments
- README / documentation files
- Any Markdown editor

> If you haven’t saved the file yet, `Ctrl+Shift+C` saves it first, then copies the link.

### Pasting after copy

After any image copy action (`Ctrl+C` / `Enter` / `Shift+Enter`), paste directly into:
- Slack / Teams / Discord
- GitHub issue / PR comment boxes
- ChatGPT / Claude / Gemini chat windows
- Any image-aware input field

---

## 8. System Tray

When you close the launcher window, Devshot hides to the tray and keeps running.

| Tray action | Result |
|---|---|
| **Single-click** tray icon | Trigger a new screenshot |
| **Right-click → Take Screenshot** | Same as above |
| **Right-click → Quit Devshot** | Fully exit the application |

A balloon notification confirms when the app hides to tray.

---

## 9. Quick-Reference — All Shortcuts

### Overlay (region selection)

| Key / Action | Result |
|---|---|
| Click + drag | Draw new selection |
| Drag inside selection | Move selection |
| Drag a handle | Resize selection |
| `←` / `→` / `↑` / `↓` | Resize that edge outward (5 px/tick) |
| `↑+←` / `↑+→` / `↓+←` / `↓+→` | Resize that corner diagonally |
| `Shift` + arrow | Move whole selection box |
| `Ctrl` + arrow | Same actions, 4× faster (20 px/tick) |
| `Enter` | Confirm → open editor |
| `Esc` | Cancel → back to launcher |

### Editor — Tool switching

| Key | Tool |
|---|---|
| `R` | Rectangle |
| `C` | Circle / Ellipse |
| `A` | Arrow |
| `L` | Line |
| `F` | Freehand pen |
| `T` | Text |
| `B` | Blur |
| `H` | Highlight |

### Editor — Object interaction

| Key / Action | Result |
|---|---|
| Click object | Select it (blue ring + resize handles) |
| Drag a blue handle | Resize the annotation |
| Click-drag selected object | Move it |
| `Delete` / `Backspace` | Delete selected object |
| `Esc` (object selected) | Deselect |
| `Esc` (nothing selected) | Close editor (no save/copy) |

### Editor — Output

| Key | Result |
|---|---|
| `Ctrl + C` | Copy image to clipboard (editor stays open) |
| `Ctrl + S` | Save to file + Close |
| `Shift + Enter` | Copy to clipboard + Close |
| `Enter` | Copy + Save + Close |
| `Ctrl + Shift + C` | Copy Markdown image link to clipboard |

### Global

| Key / Action | Result |
|---|---|
| `Ctrl + Shift + S` | Trigger screenshot from *anywhere* |
| Tray single-click | Trigger screenshot |
| Tray right-click → Quit | Exit the app |
