"""Full-screen dimmed overlay for region selection (Stages 1, 2 + HiDPI fix).

Keyboard controls (active once a selection exists):
  Arrow keys (single)           → expand the corresponding edge outward
  Shift + arrow                 → shrink the corresponding edge inward
  Two arrows held together      → expand/shrink the matching corner
  Ctrl + arrow                  → move the whole selection box
  Ctrl + Shift + arrow          → shrink using _STEP_FAST instead of _STEP_NORMAL
  Enter                         → confirm selection
  Esc                           → cancel / close overlay
"""

import enum

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import QApplication, QWidget


# ── Configurable step sizes ───────────────────────────────────────────────────

_STEP_NORMAL: int = 5    # px per timer tick for regular arrow-key movement
_STEP_FAST: int   = 20   # px per timer tick when Ctrl is held

# How often the repeat-tick fires while keys are held (ms).
# Lower → smoother/faster feel; raise if you want slower repeat.
_KEY_REPEAT_MS: int = 16  # ~60 fps


# ── Visual constants ──────────────────────────────────────────────────────────

_DIM_COLOR    = QColor(0, 0, 0, 130)
_BORDER_COLOR = QColor("#C0392B")
_HANDLE_FILL  = QColor("#C0392B")
_HANDLE_BORDER = QColor("#ffffff")
_LABEL_BG     = QColor(0, 0, 0, 170)
_HINT_BG      = QColor(0, 0, 0, 150)
_TEXT_COLOR   = QColor("#f0f0f0")
_HANDLE_SIZE  = 9                        # px, square

_HANDLE_KEYS = ["tl", "tc", "tr", "ml", "mr", "bl", "bc", "br"]

_HANDLE_CURSORS = {
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
    "tc": Qt.CursorShape.SizeVerCursor,
    "bc": Qt.CursorShape.SizeVerCursor,
    "ml": Qt.CursorShape.SizeHorCursor,
    "mr": Qt.CursorShape.SizeHorCursor,
}

_ARROW_KEYS = {
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
}

_KEY_NAMES = {
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
}


class _State(enum.Enum):
    IDLE      = "idle"
    SELECTING = "selecting"
    SELECTED  = "selected"


# ── Overlay window ────────────────────────────────────────────────────────────

class OverlayWindow(QWidget):
    """Full-screen selection overlay.

    Signals:
        region_selected(QRect)  – normalised screen rect the user confirmed.
        cancelled()             – user pressed Esc without confirming.
    """

    region_selected = Signal(QRect)
    cancelled       = Signal()

    def __init__(self, screen_pixmap: QPixmap) -> None:
        super().__init__()
        self._pixmap    = screen_pixmap
        self._state     = _State.IDLE
        self._sel       = QRect()
        self._drag_start   = QPoint()
        self._active_handle: str | None = None
        self._completed = False
        self._drag_origin  = QRect()

        # Keyboard state ──────────────────────────────────────────────────────
        # Set of currently held arrow-key Qt.Key values
        self._held_keys: set[Qt.Key] = set()
        # QTimer drives smooth repeat while keys are held
        self._key_timer = QTimer(self)
        self._key_timer.setInterval(_KEY_REPEAT_MS)
        self._key_timer.timeout.connect(self._on_key_tick)
        # Modifier flags — tracked via keyPress/Release events
        # Shift = shrink mode  |  Ctrl = move whole box  |  no Alt (clashes with browser)
        self._ctrl_held  = False
        self._shift_held = False

        self._setup_window()
        self._spawn_default_selection()

    # ── Setup ─────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        # No Qt.WindowType.Tool here — on Windows that flag explicitly prevents
        # the window from becoming the foreground window, which would break
        # keyboard focus entirely.  We hide from the taskbar via a parent
        # reference or simply accept a brief taskbar entry during capture.
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        screen = QApplication.primaryScreen()
        geo    = screen.geometry()
        self.setGeometry(geo)
        self.move(geo.topLeft())

    def _spawn_default_selection(self) -> None:
        """Place a default selection (40 % of screen) centred on the overlay.

        This gives the user an immediate target to refine with arrow keys
        without needing a mouse drag first.
        """
        screen = QApplication.primaryScreen()
        geo    = screen.geometry()
        w = int(geo.width()  * 0.40)
        h = int(geo.height() * 0.40)
        x = (geo.width()  - w) // 2
        y = (geo.height() - h) // 2
        self._sel   = QRect(x, y, w, h)
        self._state = _State.SELECTED

    # ── Handle helpers ────────────────────────────────────────────────────

    def _handles(self, rect: QRect) -> dict[str, QRect]:
        r  = rect.normalized()
        s  = _HANDLE_SIZE
        h  = s // 2
        cx, cy = r.center().x(), r.center().y()
        return {
            "tl": QRect(r.left() - h,  r.top() - h,    s, s),
            "tc": QRect(cx - h,        r.top() - h,    s, s),
            "tr": QRect(r.right() - h, r.top() - h,    s, s),
            "ml": QRect(r.left() - h,  cy - h,         s, s),
            "mr": QRect(r.right() - h, cy - h,         s, s),
            "bl": QRect(r.left() - h,  r.bottom() - h, s, s),
            "bc": QRect(cx - h,        r.bottom() - h, s, s),
            "br": QRect(r.right() - h, r.bottom() - h, s, s),
        }

    def _hit_handle(self, pos: QPoint) -> str | None:
        if not self._sel.isValid():
            return None
        for key, rect in self._handles(self._sel).items():
            if rect.adjusted(-4, -4, 4, 4).contains(pos):
                return key
        return None

    def _inside_sel(self, pos: QPoint) -> bool:
        return self._sel.normalized().contains(pos)

    # ── Resize math (mouse) ───────────────────────────────────────────────

    def _apply_handle_drag(self, handle: str, delta: QPoint) -> None:
        r  = self._drag_origin
        l, t, ri, b = r.left(), r.top(), r.right(), r.bottom()
        dx, dy = delta.x(), delta.y()
        if "l" in handle: l  += dx
        if "r" in handle: ri += dx
        if "t" in handle: t  += dy
        if "b" in handle: b  += dy
        self._sel = QRect(QPoint(l, t), QPoint(ri, b)).normalized().intersected(self.rect())

    # ── Keyboard resize logic ─────────────────────────────────────────────

    def _on_key_tick(self) -> None:
        """Called ~60 fps while arrow keys are held; applies one movement step."""
        if not self._held_keys or self._state != _State.SELECTED:
            self._key_timer.stop()
            return

        step = _STEP_FAST if self._ctrl_held and self._shift_held else _STEP_NORMAL
        left_held  = Qt.Key.Key_Left  in self._held_keys
        right_held = Qt.Key.Key_Right in self._held_keys
        up_held    = Qt.Key.Key_Up    in self._held_keys
        down_held  = Qt.Key.Key_Down  in self._held_keys

        r = self._sel.normalized()
        l, t, ri, b = r.left(), r.top(), r.right(), r.bottom()

        if self._ctrl_held and not self._shift_held:
            # ── Ctrl alone: move the whole box ─────────────────────────────
            dx = (-_STEP_NORMAL if left_held else _STEP_NORMAL if right_held else 0)
            dy = (-_STEP_NORMAL if up_held   else _STEP_NORMAL if down_held  else 0)
            # Keep the whole box on-screen without changing its size.
            dx = max(-r.left(), min(dx, self.width()  - 1 - r.right()))
            dy = max(-r.top(),  min(dy, self.height() - 1 - r.bottom()))
            self._sel = r.translated(dx, dy)
        elif self._shift_held:
            # ── Shift: shrink — each arrow moves that edge INWARD ──────────
            # Shift+←  → left edge goes right  (shrinks left side)
            # Shift+→  → right edge goes left  (shrinks right side)
            # Shift+↑  → top edge goes down    (shrinks top)
            # Shift+↓  → bottom edge goes up   (shrinks bottom)
            if left_held:  l  += step
            if right_held: ri -= step
            if up_held:    t  += step
            if down_held:  b  -= step
            # Enforce minimum so selection can't collapse or invert
            if ri - l < 20: l, ri = (l + ri - 20) // 2, (l + ri + 20) // 2
            if b  - t < 20: t, b  = (t + b  - 20) // 2, (t + b  + 20) // 2
            self._sel = QRect(QPoint(l, t), QPoint(ri, b))
        else:
            # ── Plain arrows: expand — each arrow moves that edge OUTWARD ──
            # Diagonal combos (e.g. ↑+←) move the matching corner.
            if left_held:  l  -= step
            if right_held: ri += step
            if up_held:    t  -= step
            if down_held:  b  += step
            # Never let an edge leave the screen.
            l  = max(0, l);  t = max(0, t)
            ri = min(self.width()  - 1, ri)
            b  = min(self.height() - 1, b)
            self._sel = QRect(QPoint(l, t), QPoint(ri, b))

        self.update()

    # ── Mouse events ──────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        self._drag_start = pos

        if self._state == _State.SELECTED:
            handle = self._hit_handle(pos)
            if handle:
                self._active_handle = handle
                self._drag_origin   = self._sel.normalized()
                print(f"[overlay] Mouse handle grabbed: '{handle}'")
                return
            if self._inside_sel(pos):
                self._active_handle = "move"
                self._drag_origin   = self._sel.normalized()
                print("[overlay] Mouse move-selection grabbed")
                return
            self._active_handle = None

        self._state = _State.SELECTING
        self._sel   = QRect(pos, QSize(0, 0))
        self._active_handle = None
        print(f"[overlay] Mouse drag-selection started at ({pos.x()}, {pos.y()})")

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()

        if self._state == _State.SELECTING:
            # Always normalize: QRect(p1,p2) is "invalid" when p2 is above/left
            # of p1, so paintEvent's isValid() guard would hide the drag box.
            self._sel = QRect(self._drag_start, pos).normalized()
            self.update()
            return

        if self._state == _State.SELECTED:
            if self._active_handle is None:
                h = self._hit_handle(pos)
                if h:
                    self.setCursor(_HANDLE_CURSORS[h])
                elif self._inside_sel(pos):
                    self.setCursor(Qt.CursorShape.SizeAllCursor)
                else:
                    self.setCursor(Qt.CursorShape.CrossCursor)
                return

            delta = pos - self._drag_start
            if self._active_handle == "move":
                origin = self._drag_origin
                dx = max(-origin.left(), min(delta.x(), self.width() - 1 - origin.right()))
                dy = max(-origin.top(), min(delta.y(), self.height() - 1 - origin.bottom()))
                self._sel = origin.translated(dx, dy)
            else:
                self._apply_handle_drag(self._active_handle, delta)
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._state == _State.SELECTING:
            r = self._sel.normalized()
            if r.width() > 4 and r.height() > 4:
                self._sel   = r  # store canonical (non-inverted) rect
                self._state = _State.SELECTED
                print(f"[overlay] Mouse selection created: {r.width()}×{r.height()} at ({r.x()}, {r.y()})")
            else:
                self._sel   = QRect()
                self._state = _State.IDLE
                self.setCursor(Qt.CursorShape.CrossCursor)
                print("[overlay] Selection cancelled (drag too small)")
        elif self._active_handle:
            print(f"[overlay] Mouse resize complete: {self._sel.width()}×{self._sel.height()} at ({self._sel.x()}, {self._sel.y()})")
        self._active_handle = None
        self.update()

    # ── Keyboard events ───────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:
        if event.isAutoRepeat():
            return  # Our timer owns key repeat, including X11 synthetic repeats.
        key = event.key()

        # Update modifier flags
        if key == Qt.Key.Key_Control:
            self._ctrl_held = True
            print("[keyboard] Ctrl pressed (fast / move modifier)")
            return
        if key == Qt.Key.Key_Shift:
            self._shift_held = True
            print("[keyboard] Shift pressed (shrink modifier)")
            return

        # Escape / Enter ───────────────────────────────────────────────────
        if key == Qt.Key.Key_Escape:
            print("[keyboard] Esc pressed — cancelling overlay")
            self._key_timer.stop()
            self._held_keys.clear()
            self.close()
            return

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._state == _State.SELECTED and self._sel.isValid():
                print(f"[keyboard] Enter pressed — confirming selection: {self._sel.width()}×{self._sel.height()} at ({self._sel.x()}, {self._sel.y()})")
                self._key_timer.stop()
                self._held_keys.clear()
                self._completed = True
                self.hide()
                self.region_selected.emit(self._sel.normalized())
                self.close()
            return

        # Arrow keys ───────────────────────────────────────────────────────
        if key in _ARROW_KEYS and self._state == _State.SELECTED:
            self._ctrl_held = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._held_keys.add(key)
            k_names = "+".join(_KEY_NAMES.get(k, "?") for k in self._held_keys)
            mode = "move" if (self._ctrl_held and not self._shift_held) else "shrink" if self._shift_held else "expand"
            print(f"[keyboard] Arrow active: {k_names} (mode: {mode})")
            # Do NOT fire immediately — wait one timer tick so diagonal
            # combos (e.g. ↑+←) have time to register both keys before
            # the first movement step executes.
            if not self._key_timer.isActive():
                self._key_timer.start()

    def keyReleaseEvent(self, event) -> None:
        if event.isAutoRepeat():
            return
        key = event.key()

        if key == Qt.Key.Key_Control:
            self._ctrl_held = False
            return
        if key == Qt.Key.Key_Shift:
            self._shift_held = False
            return

        if key in _ARROW_KEYS:
            self._held_keys.discard(key)
            if not self._held_keys:
                self._key_timer.stop()
                print(f"[keyboard] Keys released — final selection: {self._sel.width()}×{self._sel.height()} at ({self._sel.x()}, {self._sel.y()})")

    def focusOutEvent(self, event) -> None:
        self._key_timer.stop()
        self._held_keys.clear()
        self._ctrl_held = self._shift_held = False
        super().focusOutEvent(event)

    def closeEvent(self, event) -> None:
        self._key_timer.stop()
        if not self._completed:
            self._completed = True
            self.cancelled.emit()
        event.accept()

    # ── Paint ─────────────────────────────────────────────────────────────

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        sel = self._sel.normalized() if self._sel.isValid() else QRect()
        # Keep the frozen image aligned to the widget origin on every repaint.
        p.drawPixmap(0, 0, self._pixmap)
        p.save()
        p.setClipRegion(QRegion(self.rect()).subtracted(QRegion(sel)))
        p.fillRect(self.rect(), _DIM_COLOR)
        p.restore()

        if sel.isValid():
            # Selection border
            pen = QPen(_BORDER_COLOR, 2, Qt.PenStyle.SolidLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel)

            # Handles (only when fully selected)
            if self._state == _State.SELECTED:
                p.setPen(QPen(_HANDLE_BORDER, 1))
                p.setBrush(QBrush(_HANDLE_FILL))
                for hr in self._handles(sel).values():
                    p.drawRect(hr)

            self._draw_label(p, sel)

        self._draw_hints(p)
        p.end()

    def _draw_label(self, p: QPainter, sel: QRect) -> None:
        text = f"{sel.width()} × {sel.height()}"
        font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text)
        th = fm.height()
        lx = sel.left() + 6
        ly = sel.top() - 6
        if ly - th < 4:
            ly = sel.top() + th + 6
        pill = QRect(lx - 5, ly - th, tw + 10, th + 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_LABEL_BG))
        p.drawRoundedRect(pill, 3, 3)
        p.setPen(_TEXT_COLOR)
        p.drawText(lx, ly, text)

    def _draw_hints(self, p: QPainter) -> None:
        if self._state in (_State.IDLE, _State.SELECTING):
            hint = "Drag to select  ·  Esc to cancel"
        else:
            hint = (
                "↩ confirm  ·  Arrows expand  ·  Shift+Arrows shrink  ·  "
                "diagonal combos = corner  ·  Ctrl = move box  ·  Esc cancel"
            )

        font = QFont("Segoe UI", 9)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(hint)
        th = fm.height()
        sw = self.width()
        sh = self.height()
        hx = (sw - tw) // 2
        hy = sh - 28
        pill = QRect(hx - 12, hy - th, tw + 24, th + 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_HINT_BG))
        p.drawRoundedRect(pill, 5, 5)
        p.setPen(_TEXT_COLOR)
        p.drawText(hx, hy, hint)
