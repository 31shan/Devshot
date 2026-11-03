"""Annotation editor window — Stages 4, 6, 7, 10 & 12.

Opens after region capture and lets the user annotate the screenshot
before copying / saving.

Keyboard shortcuts
------------------
    Enter          → render + copy to clipboard + save to file + close
    Shift + Enter  → render + copy to clipboard + close (no save)
    Ctrl + S       → render + save to file + close (no clipboard)
    Ctrl + C       → copy to clipboard  (stay open, keep annotating)
    Ctrl+Shift+C   → copy Markdown image link to clipboard  (Stage 12)
    Esc            → if object selected: deselect (handled by canvas)
                     if nothing selected: close without copy/save

Event-propagation design
------------------------
QShortcut(WindowShortcut) intercepts a key BEFORE the focused widget.
We use that for Enter/Ctrl+S/Ctrl+C which the canvas never handles.
Escape is NOT a QShortcut here — the canvas handles it first (deselect),
then ignores it to bubble up to EditorWindow.keyPressEvent → close.
"""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QClipboard,
    QColor,
    QFont,
    QKeySequence,
    QPalette,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from devshot.ui.canvas import AnnotationCanvas
from devshot.ui.toolbar import AnnotationToolbar


_BG      = "#0f0f12"
_FONT_UI = "Segoe UI"

# Last saved path (module-level so markdown copy can reference it)
_last_saved_path: Path | None = None


class EditorWindow(QWidget):
    """Full annotation editor: screenshot → annotate → copy / save."""

    def __init__(self, pixmap: QPixmap) -> None:
        super().__init__()
        self._pixmap = pixmap
        self._setup_window()
        self._setup_ui()
        self._setup_shortcuts()
        self.showMaximized()
        # Force keyboard focus to the canvas after the window is fully shown.
        # `setFocus()` in _setup_ui() fires before the OS registers the window,
        # so Windows can silently redirect focus elsewhere during show().  A short
        # timer re-applies focus once the compositor has settled.
        QTimer.singleShot(80, self._force_canvas_focus)

    # ── Window & UI setup ─────────────────────────────────────────────────

    def _force_canvas_focus(self) -> None:
        """Steal keyboard focus for the editor and direct it to the canvas.

        Needed because Windows can silently redirect focus to the previously-
        active window during showMaximized().  Uses AttachThreadInput — the
        same approach as the overlay focus-steal in main.py.
        """
        self.activateWindow()
        self._canvas.setFocus(Qt.FocusReason.OtherFocusReason)

        try:
            import ctypes
            user32    = ctypes.windll.user32
            kernel32  = ctypes.windll.kernel32
            hwnd = int(self.winId())
            fg_hwnd      = user32.GetForegroundWindow()
            fg_thread_id = user32.GetWindowThreadProcessId(fg_hwnd, None)
            our_thread_id = kernel32.GetCurrentThreadId()
            if fg_thread_id and fg_thread_id != our_thread_id:
                user32.AttachThreadInput(fg_thread_id, our_thread_id, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            if fg_thread_id and fg_thread_id != our_thread_id:
                user32.AttachThreadInput(fg_thread_id, our_thread_id, False)
            print("[editor] Focus forced to editor canvas.")
        except Exception as exc:
            print(f"[editor] Warning during focus steal: {exc}")

    def _setup_window(self) -> None:
        dpr = self._pixmap.devicePixelRatio()
        w = int(self._pixmap.width()  / dpr)
        h = int(self._pixmap.height() / dpr)
        self.setWindowTitle(f"Devshot — Annotate  ({w} × {h} px)")
        self.setWindowFlags(Qt.WindowType.Window)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setAutoFillBackground(True)
        self.setPalette(pal)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Annotation canvas fills all available space
        self._canvas = AnnotationCanvas(self._pixmap, parent=self)
        layout.addWidget(self._canvas, stretch=1)

        # Toolbar pinned to the bottom
        self._toolbar = AnnotationToolbar(parent=self)
        self._toolbar.tool_changed.connect(self._canvas.set_tool)
        self._canvas.tool_changed.connect(self._toolbar.set_active)
        layout.addWidget(self._toolbar)

        # Give keyboard focus to the canvas immediately
        self._canvas.setFocus()

        # Stage 6: pause/resume Enter shortcut while inline text input is active
        self._canvas.text_input_active.connect(self._on_text_input_active)

        # Wire toolbar output buttons → editor action slots
        self._toolbar.action_triggered.connect(self._on_toolbar_action)

        # Stage 10: floating toast notification label (hidden by default)
        self._toast = QLabel("", self)
        self._toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast.setFont(QFont(_FONT_UI, 10, QFont.Weight.Bold))
        self._toast.setStyleSheet(
            "QLabel {"
            "  background: rgba(30,30,46,220);"
            "  color: #e8e8f0;"
            "  border: 1px solid #4fc3f7;"
            "  border-radius: 8px;"
            "  padding: 8px 18px;"
            "}"
        )
        self._toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast.hide)

    def _setup_shortcuts(self) -> None:
        # Enter → copy + save + close
        for seq in ("Return", "Enter"):
            QShortcut(QKeySequence(seq), self).activated.connect(
                self._action_copy_save_close
            )
        # Shift+Enter → copy + close (no file save)
        QShortcut(QKeySequence("Shift+Return"), self).activated.connect(
            self._action_copy_close
        )
        # Ctrl+S → save + close (no clipboard)
        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(
            self._action_save_close
        )
        # Ctrl+C → copy only, keep editing
        QShortcut(QKeySequence("Ctrl+C"), self).activated.connect(
            self._action_copy
        )
        # Ctrl+Shift+C → markdown image link copy  (Stage 12)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self).activated.connect(
            self._action_markdown_copy
        )

        # Keep references so we can enable/disable them (Gotcha #8)
        self._enter_shortcuts: list[QShortcut] = []
        for sc in self.findChildren(QShortcut):
            if sc.key() in (
                QKeySequence("Return"),
                QKeySequence("Enter"),
                QKeySequence("Shift+Return"),
            ):
                self._enter_shortcuts.append(sc)

    # ── Stage 10: Toast notification ──────────────────────────────────────

    def _show_toast(self, message: str, ms: int = 1800) -> None:
        """Flash a brief notification banner at the top of the editor."""
        self._toast.setText(message)
        self._toast.adjustSize()
        # Centre horizontally, 24px from top
        x = (self.width()  - self._toast.width())  // 2
        self._toast.move(x, 24)
        self._toast.show()
        self._toast.raise_()
        self._toast_timer.start(ms)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Keep toast centred if window resizes while it's visible
        if not self._toast.isHidden():
            x = (self.width() - self._toast.width()) // 2
            self._toast.move(x, 24)

    # ── Stage 6: pause Enter shortcuts while text input is active ──────────

    def _on_text_input_active(self, active: bool) -> None:
        """Enable/disable Enter shortcuts so typing text doesn't save+close."""
        for sc in self._enter_shortcuts:
            sc.setEnabled(not active)

    # ── Toolbar output button handler ─────────────────────────────────────

    def _on_toolbar_action(self, action_id: str) -> None:
        """Handle the 📋/💾/↩ buttons in the toolbar."""
        match action_id:
            case "copy":
                self._action_copy()
            case "save":
                self._action_save_close()
            case "copy_save":
                self._action_copy_save_close()

    # ── Escape handling (bubbles from canvas when nothing is selected) ────

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ── Render + action helpers ───────────────────────────────────────────

    def _render(self) -> QPixmap:
        """Bake annotations onto the screenshot at full image resolution."""
        return self._canvas.render_final()

    def _copy_to_clipboard(self, px: QPixmap) -> None:
        QApplication.clipboard().setPixmap(px, QClipboard.Mode.Clipboard)
        print("[editor] Copied to clipboard.")

    def _save_to_file(self, px: QPixmap) -> Path:
        """Save PNG to ~/devshots/YYYY-MM-DD_HH-MM-SS.png, return path."""
        global _last_saved_path
        folder = Path.home() / "devshots"
        folder.mkdir(parents=True, exist_ok=True)
        ts   = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = folder / f"{ts}.png"
        # Save at physical pixel resolution (DPR > 1 → higher quality PNG)
        px.save(str(path))
        _last_saved_path = path
        print(f"[editor] Saved → {path}")
        return path

    # ── Action slots ──────────────────────────────────────────────────────

    def _action_copy_save_close(self) -> None:
        px   = self._render()
        self._copy_to_clipboard(px)
        path = self._save_to_file(px)
        self._show_toast(f"✔ Copied & saved → {path.name}")
        QTimer.singleShot(350, self.close)

    def _action_copy_close(self) -> None:
        px = self._render()
        self._copy_to_clipboard(px)
        self._show_toast("✔ Copied to clipboard")
        QTimer.singleShot(350, self.close)

    def _action_save_close(self) -> None:
        px   = self._render()
        path = self._save_to_file(px)
        self._show_toast(f"✔ Saved → {path.name}")
        QTimer.singleShot(350, self.close)

    def _action_copy(self) -> None:
        """Copy to clipboard but keep the editor open."""
        px = self._render()
        self._copy_to_clipboard(px)
        self._show_toast("✔ Copied  (editor stays open)")

    def _action_markdown_copy(self) -> None:
        """Stage 12: copy Markdown image link  (Ctrl+Shift+C)."""
        # Prefer the most recent saved path; if none, save now
        if _last_saved_path and _last_saved_path.exists():
            path = _last_saved_path
        else:
            px   = self._render()
            path = self._save_to_file(px)
        md = f"![screenshot]({path.as_posix()})"
        QApplication.clipboard().setText(md)
        print(f"[editor] Markdown copied: {md}")
        self._show_toast("✔ Markdown link copied to clipboard")
