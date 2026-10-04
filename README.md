# Devshot

> A keyboard-first screenshot and annotation utility built for developers.

**The core workflow:**
```
Ctrl+Shift+S  →  select area  →  annotate  →  Enter
```
Done. Screenshot is on your clipboard and saved to `~/devshots/`.

---

## Features (implemented)

| Feature | Status |
|---|---|
| Global hotkey (`Ctrl+Shift+S`) | ✅ |
| System tray — hides, stays running | ✅ |
| Region selection with 8 resize handles | ✅ |
| Annotation editor (maximised) | ✅ |
| Rectangle, Circle, Arrow, Line, Freehand tools | ✅ |
| Text tool — click to place, double-click shortcut | ✅ |
| Blur tool — Gaussian blur to redact secrets | ✅ |
| Highlight tool — amber semi-transparent overlay | ✅ |
| Click to select / drag to move / Delete to remove | ✅ |
| Copy to clipboard (`Enter` / `Ctrl+C`) | ✅ |
| Save to `~/devshots/` as timestamped PNG | ✅ |
| HiDPI / DPR-aware capture and export | ✅ |

---

## Setup

```powershell
# 1. Create and activate the virtual environment (first time only)
python -m venv venv
.\venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run
python -m devshot
```

**Dependencies:** PySide6, Pillow, keyboard

---

## Key shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl + Shift + S` | Trigger screenshot (system-wide) |
| `Enter` (in editor) | Copy to clipboard + Save + Close |
| `Shift + Enter` | Copy to clipboard + Close |
| `Ctrl + S` | Save to file + Close |
| `Ctrl + C` | Copy only (stay in editor) |
| `R / C / A / L / F` | Rectangle / Circle / Arrow / Line / Freehand |
| `T` | Text tool |
| `B` | Blur tool |
| `H` | Highlight tool |
| `Delete` | Delete selected annotation |
| `Esc` | Deselect → then close editor |

---

## Documentation

| File | Purpose |
|---|---|
| [HOW_TO_USE.md](HOW_TO_USE.md) | Step-by-step guide for every feature |
| [Memory.md](Memory.md) | Architecture notes, design decisions, stage log |
| [Tips_and_Gotchas.md](Tips_and_Gotchas.md) | Known pitfalls and their fixes |
| [devshot_project_master_spec_and_roadmap.md](devshot_project_master_spec_and_roadmap.md) | Full product spec and roadmap |

---

## Roadmap (next stages)

- **Stage 8** — 8-handle resize for placed objects
- **Stage 9** — Undo / Redo (`Ctrl+Z` / `Ctrl+Y`)
- **Stage 10–12** — Notifications, save polish, markdown copy (`Ctrl+Shift+C`)
- **Stage 13** — UI polish (stroke slider, colour picker, QSS theming)
- **Stage 14** — Performance (<200 ms perceived startup)
- **Stage 15** — Multi-monitor support
- **Stage 16** — AI features (caption, explain, send-to-AI)
