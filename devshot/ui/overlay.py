"""Keyboard and mouse region selection across the frozen desktop."""

from time import monotonic

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QMouseEvent, QPainter, QPen, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from devshot.core.screenshot import DesktopSnapshot, ScreenFrame
from devshot.utils.focus import activate_window, disable_window_animations


_LEFT = Qt.Key.Key_Left
_RIGHT = Qt.Key.Key_Right
_UP = Qt.Key.Key_Up
_DOWN = Qt.Key.Key_Down
_ARROWS = {_LEFT, _RIGHT, _UP, _DOWN}
_FIRST_STEP = 2
_MAX_STEP = 64
_ACCELERATION_MS = 1200
_REPEAT_DELAY_MS = 180
_REPEAT_INTERVAL_MS = 16
_MIN_SIZE = 20
_GRAB_RETRY_MS = 40
_GRAB_ATTEMPTS = 50  # About two seconds: the desktop may still hold the shortcut's grab.

_DIM = QColor(0, 0, 0, 130)
_ACCENT = QColor("#c0392b")
_HANDLE_SIZE = 9
_CURSORS = {
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
    "tc": Qt.CursorShape.SizeVerCursor,
    "bc": Qt.CursorShape.SizeVerCursor,
    "ml": Qt.CursorShape.SizeHorCursor,
    "mr": Qt.CursorShape.SizeHorCursor,
}


def _bypass_window_manager() -> bool:
    """On X11, show the overlay without the window manager so it appears instantly.

    A managed window gets the compositor's open/close animations (GNOME zooms it
    in and shrinks it away). Override-redirect windows are never animated, which
    is how native screenshot tools behave. Wayland has no equivalent and uses the
    desktop portal instead.
    """
    return QGuiApplication.platformName() == "xcb"


def _repeat_step(elapsed_ms: float) -> int:
    progress = min(1.0, max(0.0, (elapsed_ms - _REPEAT_DELAY_MS) / _ACCELERATION_MS))
    return round(_FIRST_STEP * (_MAX_STEP / _FIRST_STEP) ** progress)


def _shrink_edges(first: int, last: int, start_step: int, end_step: int) -> tuple[int, int]:
    available = max(0, last - first + 1 - _MIN_SIZE)
    total = start_step + end_step
    if total > available:
        start_step = available * start_step // total
        end_step = available - start_step
    return first + start_step, last - end_step


class DesktopOverlay(QObject):
    """One native-pixel selection shared by the overlay windows."""

    region_selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self, snapshot: DesktopSnapshot, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.snapshot = snapshot
        self._finished = False
        self._drawing = False
        self._handle: str | None = None
        self._mouse_start = QPoint()
        self._drag_origin = QRect()
        self._held_keys: dict[int, float] = {}
        self._ctrl = self._shift = False
        self._key_timer = QTimer(self)
        self._key_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._key_timer.timeout.connect(self._repeat_keys)
        self._grab_attempts = 0
        self._grab_timer = QTimer(self)
        self._grab_timer.setSingleShot(True)
        self._grab_timer.timeout.connect(self._grab_keyboard)

        start_rect = snapshot.frames[0].native_rect
        width = max(1, int(start_rect.width() * 0.4))
        height = max(1, int(start_rect.height() * 0.4))
        self.selection = QRect(
            start_rect.x() + (start_rect.width() - width) // 2,
            start_rect.y() + (start_rect.height() - height) // 2, width, height,
        )
        self._windows = [
            OverlayWindow(self, frame, index == 0)
            for index, frame in enumerate(snapshot.frames)
        ]
        for frame in snapshot.frames:
            frame.screen.geometryChanged.connect(self.cancel)
        QApplication.instance().screenRemoved.connect(self.cancel)

    @property
    def selecting(self) -> bool:
        return self._drawing

    def show(self) -> None:
        for window in reversed(self._windows):
            window.present()

    def activate(self) -> None:
        if not self._windows:
            return
        if _bypass_window_manager():
            # Override-redirect windows never receive focus from the window
            # manager, so take the keyboard directly for Esc, Enter and arrows.
            if not self._grab_timer.isActive():
                self._grab_attempts = 0
                self._grab_keyboard()
        elif not any(window.isActiveWindow() for window in self._windows):
            activate_window(self._windows[0])

    def _grab_keyboard(self) -> None:
        if self._finished or not self._windows:
            return
        window = self._windows[0]
        handle = window.windowHandle()
        if handle is not None and window.isVisible() and handle.setKeyboardGrabEnabled(True):
            window.grabKeyboard()  # Route Qt key events to this window as well.
            return
        self._grab_attempts += 1
        if self._grab_attempts < _GRAB_ATTEMPTS:
            self._grab_timer.start(_GRAB_RETRY_MS)

    def cancel(self) -> None:
        if self._dismiss():
            self.cancelled.emit()

    def _dismiss(self) -> bool:
        if self._finished:
            return False
        self._finished = True
        self.reset_keys()
        self._grab_timer.stop()
        for window in self._windows:
            window.releaseKeyboard()
            window.hide()
            window.deleteLater()
        self._windows.clear()
        return True

    def _set_selection(self, rect: QRect) -> None:
        previous = self.selection
        if previous == rect:
            return
        self.selection = rect
        for window in self._windows:
            window.selection_changed(previous, rect)

    def _repaint(self) -> None:
        for window in self._windows:
            window.update()

    def pointer_press(self, pos: QPoint, handle: str | None) -> None:
        self.reset_keys()
        self._mouse_start = pos
        self._drag_origin = self.selection
        self._handle = handle or ("move" if self.selection.contains(pos) else None)
        if self._handle is None:
            self._drawing = True
            self._set_selection(QRect(pos, pos).intersected(self.snapshot.bounds))
            self._repaint()

    def pointer_move(self, pos: QPoint) -> None:
        delta = pos - self._mouse_start
        if self._drawing:
            self._set_selection(QRect(self._mouse_start, pos).normalized().intersected(self.snapshot.bounds))
        elif self._handle == "move":
            self._set_selection(self._move_rect(self._drag_origin, delta.x(), delta.y()))
        elif self._handle is not None:
            rect = QRect(self._drag_origin)
            if "l" in self._handle:
                rect.setLeft(rect.left() + delta.x())
            if "r" in self._handle:
                rect.setRight(rect.right() + delta.x())
            if "t" in self._handle:
                rect.setTop(rect.top() + delta.y())
            if "b" in self._handle:
                rect.setBottom(rect.bottom() + delta.y())
            self._set_selection(rect.normalized().intersected(self.snapshot.bounds))

    def pointer_release(self, pos: QPoint) -> None:
        self.pointer_move(pos)
        self._handle = None
        if self._drawing:
            self._drawing = False
            if self.selection.width() <= 4 or self.selection.height() <= 4:
                self._set_selection(QRect())
            self._repaint()

    def _move_rect(self, rect: QRect, dx: int, dy: int) -> QRect:
        bounds = self.snapshot.bounds
        dx = max(bounds.left() - rect.left(), min(dx, bounds.right() - rect.right()))
        dy = max(bounds.top() - rect.top(), min(dy, bounds.bottom() - rect.bottom()))
        return rect.translated(dx, dy)

    def key_press(self, key: int, modifiers: Qt.KeyboardModifier) -> None:
        self._ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier) or key == Qt.Key.Key_Control
        self._shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier) or key == Qt.Key.Key_Shift
        if key == Qt.Key.Key_Escape:
            self.cancel()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._drawing and any(self.selection.intersects(f.native_rect) for f in self.snapshot.frames):
                if self._dismiss():
                    self.region_selected.emit(self.selection)
        elif key in _ARROWS and key not in self._held_keys and self.selection.isValid() and not self._drawing:
            self._held_keys[key] = monotonic()
            self._step_selection({key: _FIRST_STEP})
            if not self._key_timer.isActive():
                self._key_timer.start(_REPEAT_DELAY_MS)

    def key_release(self, key: int) -> None:
        if key == Qt.Key.Key_Control:
            self._ctrl = False
        elif key == Qt.Key.Key_Shift:
            self._shift = False
        elif key in _ARROWS:
            self._held_keys.pop(key, None)
            if not self._held_keys:
                self._key_timer.stop()

    def reset_keys(self) -> None:
        self._key_timer.stop()
        self._held_keys.clear()
        self._ctrl = self._shift = False

    def _repeat_keys(self) -> None:
        if self._key_timer.interval() != _REPEAT_INTERVAL_MS:
            self._key_timer.setInterval(_REPEAT_INTERVAL_MS)
        now = monotonic()
        steps = {}
        for key, pressed_at in self._held_keys.items():
            held_ms = (now - pressed_at) * 1000
            if held_ms >= _REPEAT_DELAY_MS:
                steps[key] = _repeat_step(held_ms)
        if steps:
            self._step_selection(steps)

    def _step_selection(self, steps: dict[int, int]) -> None:
        left, right = steps.get(_LEFT, 0), steps.get(_RIGHT, 0)
        up, down = steps.get(_UP, 0), steps.get(_DOWN, 0)
        rect = self.selection
        if self._shift:
            multiplier = 2 if self._ctrl else 1
            x1, x2 = _shrink_edges(rect.left(), rect.right(), left * multiplier, right * multiplier)
            y1, y2 = _shrink_edges(rect.top(), rect.bottom(), up * multiplier, down * multiplier)
            updated = QRect(QPoint(x1, y1), QPoint(x2, y2))
        elif self._ctrl:
            updated = self._move_rect(rect, right - left, down - up)
        else:
            updated = rect.adjusted(-left, -up, right, down).intersected(self.snapshot.bounds)
        self._set_selection(updated)


class OverlayWindow(QWidget):
    """Render the shared selection in one screen's logical coordinates."""

    def __init__(self, desktop: DesktopOverlay, frame: ScreenFrame, show_hints: bool) -> None:
        super().__init__()
        self._desktop = desktop
        self._frame = frame
        self._show_hints = show_hints
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if _bypass_window_manager():
            # Tool keeps the overlay out of the dock and Alt+Tab.
            flags |= Qt.WindowType.BypassWindowManagerHint | Qt.WindowType.Tool
        self.setWindowFlags(flags)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setScreen(frame.screen)
        self.setGeometry(frame.geometry)

    def present(self) -> None:
        if _bypass_window_manager():
            # Without a window manager, the geometry set above is the full screen.
            self.setGeometry(self._frame.geometry)
            self.show()
            self.raise_()
        else:
            disable_window_animations(self)
            self.showFullScreen()

    def selection_changed(self, previous: QRect, current: QRect) -> None:
        previous_local = self._frame.overlay_rect(previous).toAlignedRect() if previous.isValid() else QRect()
        current_local = self._frame.overlay_rect(current).toAlignedRect() if current.isValid() else QRect()
        if previous_local.isValid() or current_local.isValid():
            self.update(previous_local.united(current_local).adjusted(-12, -40, 160, 12))

    def _native_point(self, event: QMouseEvent) -> QPoint:
        if QRectF(self.rect()).contains(event.position()):
            return self._frame.native_point(event.position())
        # Qt keeps sending drag events to the screen where the press started.
        # Use the cursor's actual screen to map the position at its own scale.
        cursor = QCursor.pos()
        for frame in self._desktop.snapshot.frames:
            if frame.geometry.contains(cursor):
                return frame.native_point(cursor - frame.geometry.topLeft())
        return self._frame.native_point(event.position())

    @staticmethod
    def _handles(rect: QRectF) -> dict[str, QRectF]:
        x, y = rect.center().x(), rect.center().y()
        left, right = rect.left(), rect.right()
        top, bottom = rect.top(), rect.bottom()
        positions = {
            "tl": (left, top), "tc": (x, top), "tr": (right, top),
            "ml": (left, y), "mr": (right, y),
            "bl": (left, bottom), "bc": (x, bottom), "br": (right, bottom),
        }
        half = _HANDLE_SIZE / 2
        return {key: QRectF(px - half, py - half, _HANDLE_SIZE, _HANDLE_SIZE)
                for key, (px, py) in positions.items()}

    def _hit_handle(self, position: QPointF) -> str | None:
        if not self._desktop.selection.intersects(self._frame.native_rect):
            return None
        handles = self._handles(self._frame.overlay_rect(self._desktop.selection))
        return next((key for key, area in handles.items()
                     if area.adjusted(-4, -4, 4, 4).contains(position)), None)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton and not self._desktop.selecting:
            self._desktop.cancel()  # Right-click cancels, as in other capture tools.
        elif event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self._desktop.pointer_press(self._native_point(event), self._hit_handle(event.position()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = self._native_point(event)
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._desktop.pointer_move(pos)
        else:
            handle = self._hit_handle(event.position())
            cursor = Qt.CursorShape.SizeAllCursor if self._desktop.selection.contains(pos) else Qt.CursorShape.CrossCursor
            self.setCursor(_CURSORS.get(handle, cursor))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._desktop.pointer_release(self._native_point(event))

    def keyPressEvent(self, event) -> None:
        if not event.isAutoRepeat():
            self._desktop.key_press(event.key(), event.modifiers())

    def keyReleaseEvent(self, event) -> None:
        if not event.isAutoRepeat():
            self._desktop.key_release(event.key())

    def focusOutEvent(self, event) -> None:
        self._desktop.reset_keys()
        super().focusOutEvent(event)

    def closeEvent(self, event) -> None:
        self._desktop.cancel()
        event.accept()

    def paintEvent(self, event) -> None:
        selection = self._desktop.selection
        local = self._frame.overlay_rect(selection) if selection.isValid() else QRectF()
        visible = local.intersected(QRectF(self.rect()))
        with QPainter(self) as painter:
            painter.drawPixmap(self.rect(), self._frame.pixmap, self._frame.pixmap.rect())
            painter.save()
            painter.setClipRegion(QRegion(self.rect()).subtracted(QRegion(visible.toAlignedRect())))
            painter.fillRect(self.rect(), _DIM)
            painter.restore()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(QFont("Segoe UI", 9))
            if not visible.isEmpty():
                painter.setPen(QPen(_ACCENT, 2))
                painter.drawRect(local.adjusted(0, 0, -0.5, -0.5))
                if not self._desktop.selecting:
                    painter.setPen(Qt.GlobalColor.white)
                    painter.setBrush(_ACCENT)
                    for handle in self._handles(local).values():
                        painter.drawRect(handle)
                if self._frame.native_rect.contains(selection.topLeft()):
                    self._draw_label(painter, f"{selection.width()} × {selection.height()}",
                                     round(local.left()) + 6, max(4, round(local.top()) - 27))
            if self._show_hints:
                hint = "Drag to select  ·  Esc or right-click to cancel"
                if selection.isValid() and not self._desktop.selecting:
                    hint = "Enter confirm  ·  Hold arrows to expand faster  ·  Shift shrink  ·  Ctrl move  ·  Esc cancel"
                width = painter.fontMetrics().horizontalAdvance(hint)
                self._draw_label(painter, hint, max(6, (self.width() - width) // 2), self.height() - 48)

    def _draw_label(self, painter: QPainter, text: str, x: int, y: int) -> None:
        metrics = painter.fontMetrics()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 170))
        painter.drawRoundedRect(QRect(x - 5, y, metrics.horizontalAdvance(text) + 10, metrics.height() + 5), 4, 4)
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(x, y + metrics.ascent() + 2, text)
