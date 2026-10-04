"""Full-screen dimmed overlay for region selection (Stages 1, 2 + HiDPI fix)."""

import enum

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QWidget


# ── Constants ────────────────────────────────────────────────────────────────

_DIM_COLOR = QColor(0, 0, 0, 130)          # overlay dim
_BORDER_COLOR = QColor("#C0392B")          # calm crimson
_HANDLE_FILL = QColor("#C0392B")
_HANDLE_BORDER = QColor("#ffffff")
_LABEL_BG = QColor(0, 0, 0, 170)
_HINT_BG = QColor(0, 0, 0, 150)
_TEXT_COLOR = QColor("#f0f0f0")
_HANDLE_SIZE = 9                           # px, square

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


class _State(enum.Enum):
    IDLE = "idle"
    SELECTING = "selecting"
    SELECTED = "selected"


# ── Overlay window ───────────────────────────────────────────────────────────

class OverlayWindow(QWidget):
    """Full-screen selection overlay.

    Signals:
        region_selected(QRect)  – normalised screen rect the user confirmed.
        cancelled()             – user pressed Esc without confirming.
    """

    region_selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self, screen_pixmap: QPixmap) -> None:
        super().__init__()
        self._pixmap = screen_pixmap
        self._dimmed_bg = self._build_dimmed_bg()  # pre-composited; avoids per-frame double-draw
        self._state = _State.IDLE
        self._sel = QRect()          # live selection (may be un-normalised)
        self._drag_start = QPoint()
        self._active_handle: str | None = None
        self._drag_origin = QRect()  # snapshot of _sel at drag-start
        self._setup_window()

    # ── Setup ────────────────────────────────────────────────────────────

    def _build_dimmed_bg(self) -> QPixmap:
        """Pre-render the dimmed full-screen background exactly once.

        Copies the grabbed pixmap (preserving DPR) then paints the dim colour
        on top in a single offscreen pass.  Every subsequent paintEvent can
        blit this pre-composited image in one operation instead of two, which
        eliminates the per-frame composition cost that caused the trembling
        artefact during resize-handle drags.
        """
        bg = self._pixmap.copy()           # copies pixels + devicePixelRatio
        dpr = bg.devicePixelRatio()
        p = QPainter(bg)
        # A painter on a high-DPR pixmap works in *logical* coordinates.
        # Fill the full logical extent so all physical pixels are dimmed.
        p.fillRect(0, 0, int(bg.width() / dpr), int(bg.height() / dpr), _DIM_COLOR)
        p.end()
        return bg

    def _setup_window(self) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool          # hides from taskbar
        )
        self.setWindowFlags(flags)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        # Use the primary screen's exact geometry (top-left may not be 0,0
        # on multi-monitor setups or when the taskbar shifts the work area).
        screen = QApplication.primaryScreen()
        geo = screen.geometry()
        # Move to the screen's absolute top-left so the widget coordinate system
        # lines up exactly with the pre-grabbed pixmap coordinate system.
        self.setGeometry(geo)
        self.move(geo.topLeft())

    # ── Handle helpers ───────────────────────────────────────────────────

    def _handles(self, rect: QRect) -> dict[str, QRect]:
        r = rect.normalized()
        s = _HANDLE_SIZE
        h = s // 2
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

    # ── Resize math ──────────────────────────────────────────────────────

    def _apply_handle_drag(self, handle: str, delta: QPoint) -> None:
        r = self._drag_origin
        l, t, ri, b = r.left(), r.top(), r.right(), r.bottom()
        dx, dy = delta.x(), delta.y()
        if "l" in handle: l  += dx
        if "r" in handle: ri += dx
        if "t" in handle: t  += dy
        if "b" in handle: b  += dy
        self._sel = QRect(QPoint(l, t), QPoint(ri, b))

    # ── Mouse events ─────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        self._drag_start = pos

        if self._state == _State.SELECTED:
            handle = self._hit_handle(pos)
            if handle:
                self._active_handle = handle
                self._drag_origin = self._sel.normalized()
                return
            if self._inside_sel(pos):
                self._active_handle = "move"
                self._drag_origin = self._sel.normalized()
                return
            # clicked outside → new selection
            self._active_handle = None

        self._state = _State.SELECTING
        self._sel = QRect(pos, QSize(0, 0))
        self._active_handle = None

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()

        if self._state == _State.SELECTING:
            self._sel = QRect(self._drag_start, pos)
            self.update()
            return

        if self._state == _State.SELECTED:
            if self._active_handle is None:
                # hover: update cursor only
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
                self._sel = self._drag_origin.translated(delta)
            else:
                self._apply_handle_drag(self._active_handle, delta)
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._state == _State.SELECTING:
            r = self._sel.normalized()
            if r.width() > 4 and r.height() > 4:
                self._state = _State.SELECTED
            else:
                self._sel = QRect()
                self._state = _State.IDLE
                self.setCursor(Qt.CursorShape.CrossCursor)
        self._active_handle = None
        self.update()

    # ── Keyboard events ──────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.cancelled.emit()
            self.close()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._state == _State.SELECTED and self._sel.isValid():
                self.region_selected.emit(self._sel.normalized())
                self.close()

    # ── Paint ────────────────────────────────────────────────────────────

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1 — pre-composited dimmed background (single blit; no per-frame composition)
        p.drawPixmap(0, 0, self._dimmed_bg)

        sel = self._sel.normalized() if self._sel.isValid() else QRect()

        if sel.isValid():
            # 3 — restore crisp image inside selection (remove dim).
            #     The pixmap lives in *physical* pixels; `sel` is in *logical*
            #     widget coords.  Multiply by DPR to get the correct source region.
            dpr = self._pixmap.devicePixelRatio()
            sel_phys = QRect(
                int(sel.x()     * dpr), int(sel.y()      * dpr),
                int(sel.width() * dpr), int(sel.height() * dpr),
            )
            p.drawPixmap(sel, self._pixmap, sel_phys)

            # 4 — border
            pen = QPen(_BORDER_COLOR, 2, Qt.PenStyle.SolidLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel)

            # 5 — handles (only when selected, not while dragging new)
            if self._state == _State.SELECTED:
                p.setPen(QPen(_HANDLE_BORDER, 1))
                p.setBrush(QBrush(_HANDLE_FILL))
                for hr in self._handles(sel).values():
                    p.drawRect(hr)

            # 6 — dimensions label
            self._draw_label(p, sel)

        # 7 — bottom hint bar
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
            hint = "↩ Enter to capture  ·  Drag handles to resize  ·  Esc to cancel"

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
