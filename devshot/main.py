"""Launcher and application lifecycle for Windows and Linux.

Windows/X11 capture the primary screen before region selection. Wayland delegates
capture to the desktop portal. Both flows open the same annotation editor.
"""

import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from devshot.core.screenshot import ScreenshotEngine
from devshot.ui.overlay import OverlayWindow
from devshot.ui.tray import TrayManager, make_app_icon
from devshot.utils.hotkey import GlobalHotkeyManager
from devshot.ui.editor import EditorWindow
from devshot import __version__
from devshot.utils.focus import activate_window
from devshot.utils.instance import AppInstance
from devshot.utils.linux_install import DESKTOP_ID, LinuxInstallation
from devshot.utils.windows_install import WindowsInstallation


# ── Palette & style helpers ──────────────────────────────────────────────────

_BG       = "#0f0f12"
_SURFACE  = "#1a1a22"
_BORDER   = "#252535"
_ACCENT   = "#C0392B"
_GREEN    = "#2ecc71"
_MUTED    = "#555570"
_TEXT     = "#e8e8f0"
_SUBTEXT  = "#666680"

_FONT_UI = "Segoe UI"


def _btn_style(primary: bool = False) -> str:
    bg  = _ACCENT if primary else _SURFACE
    fg  = "#ffffff" if primary else "#aaaacc"
    hbg = "#a93226" if primary else "#22222e"
    return (
        f"QPushButton {{"
        f"  background:{bg}; color:{fg};"
        f"  border: 1px solid {'#a93226' if primary else _BORDER};"
        f"  border-radius: 7px;"
        f"  font-family:'{_FONT_UI}'; font-size:11px; font-weight:600;"
        f"  padding: 8px 20px;"
        f"}}"
        f"QPushButton:hover {{ background:{hbg}; }}"
        f"QPushButton:pressed {{ background:{'#922b21' if primary else '#1a1a24'}; }}"
    )


# ── Preview widget ───────────────────────────────────────────────────────────

class PreviewPanel(QLabel):
    """Shows the last captured region as a scaled thumbnail."""

    _MAX_H = 200

    def __init__(self) -> None:
        super().__init__()
        self._reset()

    def _reset(self) -> None:
        self.setFixedHeight(self._MAX_H)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background:{_SURFACE}; border:1px solid {_BORDER};"
            f"border-radius:8px; color:{_MUTED}; font-family:'{_FONT_UI}';"
            f"font-size:11px;"
        )
        self.setText("No capture yet")
        self.setPixmap(QPixmap())  # clear any previous image

    def show_capture(self, pixmap: QPixmap, rect: QRect) -> None:
        scaled = pixmap.scaled(
            self.width() - 16, self._MAX_H - 16,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)
        self.setText("")
        self.setToolTip(f"Captured {rect.width()} × {rect.height()} px")


# ── Main launcher window ─────────────────────────────────────────────────────

class LauncherWindow(QWidget):

    def __init__(self) -> None:
        super().__init__()
        self._overlay: OverlayWindow | None = None
        self._editor: EditorWindow | None = None   # kept alive until replaced
        self._tray: TrayManager | None = None
        self._hotkey: GlobalHotkeyManager | None = None
        self._capture_active = False
        self._portal = None
        self._installation = WindowsInstallation.current() or LinuxInstallation.current()
        self._return_to_launcher = True
        self._capture_timer = QTimer(self)
        self._capture_timer.setSingleShot(True)
        self._capture_timer.timeout.connect(self._grab_and_show)
        self._setup_ui()
        self._setup_hotkey()          # in-window fallback shortcut
        self._setup_tray_and_hotkey() # Stage 3: tray + global hotkey

    # ── UI construction ──────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setWindowTitle("Devshot")
        self.setFixedWidth(520)
        self.setWindowFlags(Qt.WindowType.Window)

        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setAutoFillBackground(True)
        self.setPalette(pal)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(0)

        # — Header ——————————————————————————————————————————————————————
        header = QHBoxLayout()
        header.setSpacing(10)

        dot = QLabel("●")
        dot.setFont(QFont(_FONT_UI, 18))
        dot.setStyleSheet(f"color:{_ACCENT};")

        title = QLabel("Devshot")
        title.setFont(QFont(_FONT_UI, 20, QFont.Weight.Bold))
        title.setStyleSheet(f"color:{_TEXT}; letter-spacing:1px;")

        badge = QLabel(f"v{__version__}")
        badge.setFont(QFont(_FONT_UI, 8, QFont.Weight.Bold))
        badge.setStyleSheet(
            f"color:{_ACCENT}; background:#2a0a0a;"
            f"padding:3px 8px; border-radius:4px; letter-spacing:1px;"
        )
        badge.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        header.addWidget(dot)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(badge)
        root.addLayout(header)
        root.addSpacing(4)

        sub = QLabel("Capture  ·  Annotate  ·  Copy & Save")
        sub.setFont(QFont(_FONT_UI, 10))
        sub.setStyleSheet(f"color:{_SUBTEXT};")
        root.addWidget(sub)
        root.addSpacing(22)

        # — Preview ————————————————————————————————————————————————————
        if self._installation is None:
            self._preview = PreviewPanel()
            root.addWidget(self._preview)
            root.addSpacing(16)

        # — Status label ——————————————————————————————————————————————
        self._status = QLabel("Ready — take your first screenshot")
        self._status.setFont(QFont(_FONT_UI, 10))
        self._status.setStyleSheet(f"color:{_MUTED};")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setWordWrap(True)
        root.addWidget(self._status)
        root.addSpacing(20)

        # — Buttons ————————————————————————————————————————————————————
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._shot_btn = QPushButton("Take Screenshot")
        self._shot_btn.setStyleSheet(_btn_style(primary=True))
        self._shot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._shot_btn.setFixedHeight(40)
        self._shot_btn.clicked.connect(self._trigger)

        self._background_btn = QPushButton("Run in background" if self._installation else "Quit")
        self._background_btn.setStyleSheet(_btn_style(primary=False))
        self._background_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._background_btn.setFixedHeight(40)
        if self._installation:
            self._background_btn.clicked.connect(self._run_in_background)
        else:
            self._background_btn.setFixedWidth(80)
            self._background_btn.clicked.connect(QApplication.instance().quit)

        btn_row.addWidget(self._shot_btn)
        btn_row.addWidget(self._background_btn)
        root.addLayout(btn_row)
        root.addSpacing(14)

        if self._installation:
            self._add_install_controls(root)

        # — Hint ————————————————————————————————————————————————————————
        if isinstance(self._installation, LinuxInstallation):
            hint_text = "Reopen Devshot from your app menu or tray. Set Ctrl+Alt+S in your desktop shortcuts."
        elif self._installation:
            hint_text = "Find Devshot near the Windows clock."
        else:
            hint_text = "Ctrl+Alt+S to capture  ·  Linux: bind devshot --capture in desktop settings"
        hint = QLabel(hint_text)
        hint.setWordWrap(True)
        hint.setFont(QFont(_FONT_UI, 8))
        hint.setStyleSheet(f"color:{_MUTED};")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(hint)

        self.adjustSize()

    def _add_install_controls(self, root: QVBoxLayout) -> None:
        row = QHBoxLayout()
        linux = isinstance(self._installation, LinuxInstallation)
        self._startup = QCheckBox("Start at login" if linux else "Start with Windows")
        self._startup.setStyleSheet(f"color: {_TEXT};")
        try:
            self._startup.setChecked(self._installation.starts_at_login())
        except OSError as exc:
            self._startup.setEnabled(False)
            self._startup.setToolTip(str(exc))
        self._startup.clicked.connect(self._change_startup)
        row.addWidget(self._startup)
        row.addStretch()

        uninstall = QPushButton("Uninstall Devshot")
        uninstall.setStyleSheet(_btn_style())
        uninstall.clicked.connect(self._uninstall)
        row.addWidget(uninstall)
        root.addLayout(row)
        root.addSpacing(12)
        if linux:
            copy_command = QPushButton("Copy capture shortcut command")
            copy_command.setStyleSheet(_btn_style())
            copy_command.clicked.connect(self._copy_capture_command)
            root.addWidget(copy_command, alignment=Qt.AlignmentFlag.AlignLeft)
            root.addSpacing(10)

    def _copy_capture_command(self) -> None:
        QApplication.clipboard().setText(self._installation.capture_command)
        self._status.setText("Command copied — paste it into your desktop’s shortcut settings.")

    def _change_startup(self, enabled: bool) -> None:
        try:
            self._installation.set_start_at_login(enabled)
        except OSError as exc:
            self._startup.setChecked(not enabled)
            QMessageBox.warning(self, "Startup setting", str(exc))

    def _uninstall(self) -> None:
        if self._capture_active:
            return
        choice = QMessageBox.question(
            self, "Uninstall Devshot",
            "Remove Devshot from this PC? Your saved screenshots will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        try:
            self._installation.uninstall()
        except OSError as exc:
            QMessageBox.warning(self, "Could not start uninstall", str(exc))
            return
        QApplication.instance().quit()

    def show_launcher(self) -> None:
        if self._capture_active:
            if self._editor is not None:
                activate_window(self._editor, self._editor.focusWidget())
            elif self._overlay is not None:
                activate_window(self._overlay)
            return
        self.showNormal()
        activate_window(self)

    def can_run_in_background(self) -> bool:
        return self._tray is not None or isinstance(self._installation, LinuxInstallation)

    def _run_in_background(self) -> None:
        if self.can_run_in_background():
            self.hide()
            if self._tray is not None:
                self._tray.notify("Devshot is running", "Use the tray menu to capture, reopen, or quit.")
        else:
            QApplication.instance().quit()

    def _setup_hotkey(self) -> None:
        """In-window shortcut — acts as a reliable fallback when the window is focused."""
        sc = QShortcut(QKeySequence("Ctrl+Alt+S"), self)
        sc.activated.connect(self._trigger)

    def _setup_tray_and_hotkey(self) -> None:
        """Stage 3: system tray icon + OS-level global hotkey."""
        from PySide6.QtWidgets import QSystemTrayIcon

        # -- Tray --
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = TrayManager(parent=self)
            self._tray.screenshot_triggered.connect(self._trigger)
            self._tray.launcher_requested.connect(self.show_launcher)
        elif isinstance(self._installation, WindowsInstallation):
            self._background_btn.setText("Quit")
            self._background_btn.setToolTip("No system tray is available in this Windows session.")

        # -- Global hotkey --
        self._hotkey = GlobalHotkeyManager(parent=self)
        ok = self._hotkey.register()
        if ok:
            self._hotkey.activated.connect(self._trigger)
            self._status.setText("Ready — Ctrl+Alt+S active system-wide")
        elif isinstance(self._installation, LinuxInstallation):
            self._status.setText("Ready — take a screenshot or use your desktop capture shortcut")
        elif self._installation:
            self._status.setText("Ready — use Take Screenshot or the Devshot tray icon")
        else:
            self._status.setText("Ready — use the button, tray, or desktop shortcut (devshot --capture)")

        # Unregister hotkey cleanly when the application exits
        QApplication.instance().aboutToQuit.connect(self._hotkey.unregister)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        """Hide to tray instead of quitting (quit via tray → Quit Devshot)."""
        if self._tray is not None:
            event.ignore()
            self._run_in_background()
        else:
            # No system tray — allow normal quit
            event.accept()
            QApplication.instance().quit()

    # ── Screenshot flow ──────────────────────────────────────────────────

    def _trigger(self) -> None:
        if self._capture_active:
            if self._editor is not None:
                activate_window(self._editor, self._editor._canvas)
            return
        self._capture_active = True
        self._return_to_launcher = self.isVisible() or not self.can_run_in_background()
        print("[capture] Triggered — hiding launcher window...")
        self._shot_btn.setEnabled(False)
        self._status.setText("Preparing…")
        self.hide()
        # Wait for the OS to redraw the desktop without our window
        self._capture_timer.start(150)

    def _grab_and_show(self) -> None:
        if sys.platform.startswith("linux") and (
            os.environ.get("XDG_SESSION_TYPE") == "wayland" or os.environ.get("WAYLAND_DISPLAY")
        ):
            try:
                from devshot.core.portal import PortalCapture

                self._portal = PortalCapture(self)
                self._portal.captured.connect(self._open_editor)
                self._portal.cancelled.connect(self._on_cancelled)
                self._portal.failed.connect(self._capture_failed)
                self._portal.start()
            except Exception as exc:
                self._capture_failed(str(exc))
            return
        try:
            screen_px = ScreenshotEngine.grab_fullscreen()
        except Exception as exc:
            self._capture_failed(str(exc))
            return
        dpr = screen_px.devicePixelRatio()
        print(f"[capture] Fullscreen grabbed: {screen_px.width()}×{screen_px.height()} physical px (DPR: {dpr:.2f})")
        self._overlay = OverlayWindow(screen_px)
        self._overlay.region_selected.connect(
            lambda rect: self._on_captured(screen_px, rect)
        )
        self._overlay.cancelled.connect(self._on_cancelled)
        self._overlay.showFullScreen()
        print("[overlay] Overlay window shown full-screen, scheduling focus acquisition...")
        # 80 ms gives Windows time to register the HWND with the desktop
        # compositor before we attempt to steal foreground focus.
        QTimer.singleShot(80, self._force_overlay_focus)

    def _force_overlay_focus(self) -> None:
        """Steal keyboard focus from whatever app currently owns the foreground.

        Windows blocks SetForegroundWindow() when the calling process does not
        own the foreground.  The solution is AttachThreadInput: we attach our
        Qt UI thread to the foreground app's UI thread, temporarily inheriting
        its foreground rights, call SetForegroundWindow, then detach.
        This is the documented Win32 pattern for this exact problem.
        """
        if self._overlay is None:
            return

        activate_window(self._overlay)

    def _on_captured(self, screen_px: QPixmap, rect: QRect) -> None:
        print(f"[capture] Region confirmed: {rect.width()}×{rect.height()} at ({rect.x()}, {rect.y()})")
        self._overlay = None
        try:
            cropped = ScreenshotEngine.crop_region(screen_px, rect)
            self._open_editor(cropped)
        except Exception as exc:
            self._capture_failed(str(exc))

    def _open_editor(self, cropped: QPixmap) -> None:
        # Open the annotation editor (keep reference to prevent GC)
        self._editor = EditorWindow(cropped)
        print("[editor] Annotation editor opened")
        self._status.setText(
            f"✓ Captured {cropped.width()} × {cropped.height()} physical px"
        )
        self._status.setStyleSheet(
            f"color:{_GREEN}; font-family:'{_FONT_UI}'; font-size:10px;"
        )
        # Keep the launcher HIDDEN while the editor is open — showing it here
        # would bring it on top of (or behind) the editor window, causing confusion.
        # Instead, reveal the launcher only after the editor is closed.
        self._editor.destroyed.connect(self._on_editor_closed)

    def _on_editor_closed(self) -> None:
        """Called when the EditorWindow is destroyed — restore the launcher."""
        self._editor = None
        self._finish_capture()

    def _finish_capture(self) -> None:
        self._capture_active = False
        self._overlay = None
        if self._portal is not None:
            self._portal.deleteLater()
            self._portal = None
        self._shot_btn.setEnabled(True)
        if self._return_to_launcher:
            self.show()
            self.activateWindow()

    def _capture_failed(self, message: str) -> None:
        self._return_to_launcher = True
        self._status.setText("Capture failed: " + message)
        self._finish_capture()

    def _on_cancelled(self) -> None:
        print("[capture] Capture cancelled by user — returning to launcher")
        self._status.setText("Cancelled")
        self._status.setStyleSheet(f"color:{_MUTED}; font-family:'{_FONT_UI}'; font-size:10px;")
        self._finish_capture()


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Devshot screenshot and annotation utility")
    parser.add_argument("--version", action="version", version=__version__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="start a capture in the running instance")
    mode.add_argument("--background", action="store_true", help="start in the background")
    mode.add_argument("--quit", action="store_true", help="quit an idle running instance")
    mode.add_argument("--install", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv)
    app.setApplicationName("Devshot")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Devshot")
    if sys.platform.startswith("linux"):
        app.setDesktopFileName(DESKTOP_ID)
    app.setWindowIcon(make_app_icon())
    app.setQuitOnLastWindowClosed(False)  # quit via tray menu only

    if args.self_test:
        from devshot.utils.smoke import smoke_test

        smoke_test()
        return

    if args.install:
        if not sys.platform.startswith("linux") or not getattr(sys, "frozen", False) or os.geteuid() == 0:
            parser.error("Install the packaged Linux build as your regular desktop user.")
        try:
            installer = LinuxInstallation.for_user()
            installer.install(Path(sys.executable).resolve().parent)
            installer.open_app()
        except OSError as exc:
            QMessageBox.critical(None, "Could not install Devshot", str(exc))
            sys.exit(1)
        return

    instance = AppInstance(app)
    command = "quit" if args.quit else "capture" if args.capture else "background" if args.background else "show"
    try:
        if not instance.start_or_forward(command):
            return
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    if args.quit:
        instance.close()
        return
    app.aboutToQuit.connect(instance.close)
    win = LauncherWindow()
    def handle_command(request: str) -> None:
        if request == "capture":
            win._trigger()
        elif request == "show":
            win.show_launcher()
        elif request == "quit":
            if win._capture_active:
                win.show_launcher()
            else:
                app.quit()

    instance.command_received.connect(handle_command)
    app.aboutToQuit.connect(lambda: win._portal.cancel() if win._portal else None)
    start_hidden = args.background and win.can_run_in_background()
    if not start_hidden and not (args.capture and isinstance(win._installation, LinuxInstallation)):
        win.show()
    if args.capture:
        QTimer.singleShot(0, win._trigger)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
