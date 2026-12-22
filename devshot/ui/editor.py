"""Annotation editor window — Stages 4, 6, 7, 10 & 12.

Opens after region capture and lets the user annotate the screenshot
before copying / saving.

Keyboard shortcuts
------------------
    Enter          → render + copy to clipboard + save to file + close
    Shift + Enter  → render + copy to clipboard + close (no save)
    Ctrl + S       → render + save to file + close (no clipboard)
    Ctrl + C       → copy to clipboard  (stay open, keep annotating)
    Ctrl+Z / Ctrl+Y → undo / redo
    Ctrl + 1       → toggle the 100% (actual pixels) view
    Ctrl+Shift+C   → copy Markdown image link to clipboard  (Stage 12)
    Esc            → if object selected: deselect (handled by canvas)
                     if nothing selected: close, confirming unexported work

Event-propagation design
------------------------
QShortcut(WindowShortcut) intercepts a key BEFORE the focused widget.
We use that for Enter/Ctrl+S/Ctrl+C which the canvas never handles.
Escape is NOT a QShortcut here — the canvas handles it first (deselect),
then ignores it to bubble up to EditorWindow.keyPressEvent → close.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import (
    QCloseEvent,
    QClipboard,
    QColor,
    QFont,
    QKeySequence,
    QPalette,
    QPixmap,
    QScreen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from devshot.ui.canvas import AnnotationCanvas
from devshot.ui.toolbar import AnnotationToolbar
from devshot.core.export import display_path, save_png
from devshot.utils.focus import activate_window


_BG      = "#0f0f12"
_FONT_UI = "Segoe UI"

class EditorWindow(QWidget):
    """Full annotation editor: screenshot → annotate → copy / save."""

    def __init__(self, pixmap: QPixmap, screen: QScreen | None = None) -> None:
        super().__init__()
        self._pixmap = pixmap
        self._saved_path: Path | None = None
        self._saved_digest: bytes | None = None
        self._copied_digest: bytes | None = None
        self._closing = False
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._setup_window()
        self._setup_ui()
        self._setup_shortcuts()
        self._size_for_screen(screen or self.screen())
        self.showMaximized()
        # Force keyboard focus to the canvas after the window is fully shown.
        # `setFocus()` in _setup_ui() fires before the OS registers the window,
        # so Windows can silently redirect focus elsewhere during show().  A short
        # timer re-applies focus once the compositor has settled.
        self._focus_timer = QTimer(self)
        self._focus_timer.setSingleShot(True)
        self._focus_timer.timeout.connect(self._force_canvas_focus)
        self._focus_timer.start(80)

    # ── Window & UI setup ─────────────────────────────────────────────────

    def _force_canvas_focus(self) -> None:
        """Steal keyboard focus for the editor and direct it to the canvas.

        Needed because Windows can silently redirect focus to the previously-
        active window during showMaximized().  Uses AttachThreadInput — the
        same approach as the overlay focus-steal in main.py.
        """
        activate_window(self, self._canvas)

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

    def _size_for_screen(self, screen: QScreen) -> None:
        self.setScreen(screen)
        available = screen.availableGeometry()
        image_size = self._pixmap.deviceIndependentSize()
        preferred = QSize(
            round(image_size.width()) + 80,
            round(image_size.height()) + 80 + self._toolbar.sizeHint().height(),
        ).expandedTo(QSize(760, 360)).expandedTo(self.minimumSizeHint())
        self.resize(preferred.boundedTo(available.size() * 0.9))
        self.move(available.center() - self.rect().center())

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Annotation canvas fills all available space
        self._canvas = AnnotationCanvas(self._pixmap, parent=self)
        self._canvas.setMinimumHeight(160)
        layout.addWidget(self._canvas, stretch=1)

        # Toolbar pinned to the bottom
        self._toolbar = AnnotationToolbar(parent=self)
        self._toolbar.tool_changed.connect(self._canvas.set_tool)
        self._canvas.tool_changed.connect(self._toolbar.set_active)
        self._canvas.history_changed.connect(self._toolbar.set_history_enabled)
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
        QShortcut(QKeySequence("Ctrl+Z"), self).activated.connect(self._canvas.undo)
        for seq in ("Ctrl+Y", "Ctrl+Shift+Z"):
            QShortcut(QKeySequence(seq), self).activated.connect(self._canvas.redo)

        QShortcut(QKeySequence("Ctrl+1"), self).activated.connect(
            self._canvas.toggle_actual_size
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
        self._toolbar.set_export_shortcuts_enabled(not active)
        for sc in self._enter_shortcuts:
            sc.setEnabled(not active)
        # Let the inline editor own copy/save/undo keys while typing.
        for sc in self.findChildren(QShortcut):
            if sc not in self._enter_shortcuts:
                sc.setEnabled(not active)

    # ── Toolbar output button handler ─────────────────────────────────────

    def _on_toolbar_action(self, action_id: str) -> None:
        """Handle the history and export buttons in the toolbar."""
        match action_id:
            case "undo":
                self._canvas.undo()
            case "redo":
                self._canvas.redo()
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

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closing and self._canvas.has_annotations():
            if self._saved_digest is not None or self._copied_digest is not None:
                digest = self._image_digest(self._render())
                if digest in (self._saved_digest, self._copied_digest):
                    event.accept()
                    return
            result = QMessageBox.question(
                self, "Discard annotations?", "Close the editor and discard your unexported annotations?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if result != QMessageBox.StandardButton.Discard:
                event.ignore()
                return
        event.accept()

    # ── Render + action helpers ───────────────────────────────────────────

    def _render(self) -> QPixmap:
        """Bake annotations onto the screenshot at full image resolution."""
        return self._canvas.render_final()

    def _copy_to_clipboard(self, px: QPixmap) -> None:
        QApplication.clipboard().setPixmap(px, QClipboard.Mode.Clipboard)
        print("[editor] Copied to clipboard.")

    @staticmethod
    def _image_digest(px: QPixmap) -> bytes | None:
        image = px.toImage()
        return sha256(image.constBits()).digest() if not image.isNull() else None

    def _save_to_file(self, px: QPixmap) -> Path:
        """Save a PNG or reuse the last file if the rendered pixels match."""
        digest = self._image_digest(px)
        if self._saved_path and self._saved_path.exists() and digest == self._saved_digest:
            return self._saved_path
        path = save_png(px)
        self._saved_path = path
        self._saved_digest = digest
        return path

    # ── Action slots ──────────────────────────────────────────────────────

    def _action_copy_save_close(self) -> None:
        if self._closing:
            return
        px   = self._render()
        self._copy_to_clipboard(px)
        path = self._try_save(px)
        if path is None:
            return
        self._show_toast(f"✔ Copied & saved → {display_path(path)}")
        self._close_after_action()

    def _action_copy_close(self) -> None:
        if self._closing:
            return
        px = self._render()
        self._copy_to_clipboard(px)
        self._show_toast("✔ Copied to clipboard")
        self._close_after_action()

    def _action_save_close(self) -> None:
        if self._closing:
            return
        px   = self._render()
        path = self._try_save(px)
        if path is None:
            return
        self._show_toast(f"✔ Saved → {display_path(path)}")
        self._close_after_action()

    def _action_copy(self) -> None:
        """Copy to clipboard but keep the editor open."""
        px = self._render()
        self._copy_to_clipboard(px)
        self._copied_digest = self._image_digest(px)
        self._show_toast("✔ Copied  (editor stays open)")

    def _action_markdown_copy(self) -> None:
        """Stage 12: copy Markdown image link  (Ctrl+Shift+C)."""
        path = self._try_save(self._render())
        if path is None:
            return
        # Escape spaces/parentheses in local links. This does not upload images.
        md = f"![screenshot]({path.resolve().as_uri()})"
        QApplication.clipboard().setText(md)
        self._show_toast("✔ Markdown link copied to clipboard")

    def _try_save(self, px: QPixmap) -> Path | None:
        try:
            return self._save_to_file(px)
        except OSError as exc:
            self._show_toast(f"Save failed: {exc}", ms=6000)
            return None

    def _close_after_action(self) -> None:
        self._closing = True
        self._canvas.setEnabled(False)
        self._toolbar.setEnabled(False)
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self.close)
        self._close_timer.start(350)
