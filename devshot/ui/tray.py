"""System tray manager — Stage 3.

Provides a persistent tray icon so Devshot stays alive as a background
utility even when the launcher window is closed.
"""

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


# ── Icon factory ─────────────────────────────────────────────────────────────

def make_app_icon() -> QIcon:
    """Draw a minimal camera-dot icon entirely in Qt (no asset files needed)."""
    size = 64          # draw at 64 × 64; the OS will scale down for the tray
    px = QPixmap(size, size)
    px.fill(QColor(0, 0, 0, 0))   # transparent background

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Outer crimson filled circle (camera body)
    p.setPen(QColor("#C0392B"))
    p.setBrush(QBrush(QColor("#C0392B")))
    p.drawEllipse(3, 3, size - 6, size - 6)

    # Inner white ring (lens outline)
    p.setPen(QColor("#ffffff"))
    p.setBrush(QBrush(QColor("#ffffff")))
    inner = size // 4
    p.drawEllipse(inner, inner, size - 2 * inner, size - 2 * inner)

    # Tiny crimson dot (lens aperture)
    p.setPen(QColor("#C0392B"))
    p.setBrush(QBrush(QColor("#C0392B")))
    dot = size // 7
    cx = cy = size // 2
    p.drawEllipse(cx - dot, cy - dot, dot * 2, dot * 2)

    p.end()
    return QIcon(px)


# ── Tray manager ─────────────────────────────────────────────────────────────

class TrayManager(QObject):
    """Owns a QSystemTrayIcon with a right-click menu.

    Signals:
        screenshot_triggered — emitted when the user asks for a capture
                               (menu action OR single-click on tray icon).
    """

    screenshot_triggered = Signal()
    launcher_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(make_app_icon())
        self._tray.setToolTip("Devshot · Take Screenshot")
        self._build_menu()
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    # ── Internal ─────────────────────────────────────────────────────────

    def _build_menu(self) -> None:
        self._menu = menu = QMenu()

        act_shot = menu.addAction("📷  Take Screenshot")
        act_shot.triggered.connect(self.screenshot_triggered)
        act_open = menu.addAction("Open Devshot")
        act_open.triggered.connect(self.launcher_requested)

        menu.addSeparator()

        act_quit = menu.addAction("Quit Devshot")
        act_quit.triggered.connect(QApplication.instance().quit)

        self._tray.setContextMenu(menu)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # Single-click on the tray icon → trigger a screenshot immediately
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.screenshot_triggered.emit()

    # ── Public helpers ────────────────────────────────────────────────────

    def notify(self, title: str, message: str, duration_ms: int = 2500) -> None:
        """Show a tray balloon notification."""
        self._tray.showMessage(
            title, message,
            QSystemTrayIcon.MessageIcon.Information,
            duration_ms,
        )
