# Repository Guidelines

## Project Structure & Module Organization

Devshot is a keyboard-first screenshot and annotation desktop app built with Python and PySide6.

- `devshot/__main__.py` enables module execution; `main.py` coordinates the launcher and capture workflow.
- `devshot/core/` contains screenshot capture and annotation objects.
- `devshot/ui/` contains the selection overlay, canvas, editor, toolbar, and system tray.
- `devshot/utils/hotkey.py` registers the Windows Ctrl+Alt+S hotkey (RegisterHotKey); `devshot/utils/linux_shortcut.py` binds it in GNOME; `devshot/tools/` is currently a placeholder.
- `README.md` covers setup; `HOW_TO_USE.md` describes user workflows. Dependencies live in `requirements.txt`.

There are no dedicated tests or asset directories. Styling is embedded in the Python UI modules.

## Build, Test, and Development Commands

Run these PowerShell commands from the repository root:

```powershell
python -m venv venv                              # First-time environment setup
.\venv\Scripts\python -m pip install -r requirements.txt
.\venv\Scripts\python -m devshot                  # Launch the desktop app
.\venv\Scripts\python -m compileall -q devshot    # Check Python syntax
```

The app runs from source; no packaging pipeline, automated test command, formatter, or linter is configured. Syntax checks do not validate GUI behavior.

## Coding Style & Naming Conventions

Use four-space indentation, `snake_case` for modules/functions/variables, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants. Prefix internal helpers with `_`. Follow existing type hints, docstrings, and explicit PySide6 imports.

Keep capture logic in `core/` and widget behavior in `ui/`. Preserve the distinction between logical screen coordinates and physical image pixels. Deliver keyboard callbacks through Qt signals before updating widgets.

## Testing Guidelines

No test framework or coverage threshold is established. Manually verify `Ctrl+Alt+S`, region selection and resizing, annotation placement/editing, clipboard export, PNG saving, Escape behavior, and tray shutdown. Check changed capture behavior at standard and high DPI scaling. Record the OS, scaling, and results in the PR.

If adding automated tests, place them under `tests/` with `test_*.py` filenames and document the runner and dependencies.

## Commit & Pull Request Guidelines

Recent commits mostly use `feat:` followed by a short description. Continue that style for features; use clear, imperative summaries and keep changes focused.

PRs should explain the behavior change, link relevant issues, list verification performed, and include screenshots for UI changes. Update usage documentation when shortcuts or workflows change. Keep virtual environments, generated captures, and sensitive screenshot content out of commits; exports default to `~/devshots/`.
