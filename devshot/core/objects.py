"""Editable annotations stored in logical image coordinates (physical pixels / DPR).

The canvas transforms these coordinates for display. Exports paint directly onto
a copy of the captured pixmap, preserving its resolution and device pixel ratio.
Box shapes and endpoints support resizing; text and pen strokes support movement.
"""

from __future__ import annotations

import enum
import math

from devshot.core.blur import _pillow_blur
from devshot.core.screenshot import physical_rect

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)


# ── Tool enumeration ──────────────────────────────────────────────────────────

class ToolType(enum.Enum):
    SELECT    = "select"
    RECT      = "rect"
    CIRCLE    = "circle"
    ARROW     = "arrow"
    LINE      = "line"
    FREEHAND  = "freehand"
    TEXT      = "text"       # Stage 6
    BLUR      = "blur"       # Stage 7
    HIGHLIGHT = "highlight"  # Stage 7


# ── UID generator ─────────────────────────────────────────────────────────────

_counter = 0


def _next_id() -> int:
    global _counter
    _counter += 1
    return _counter


# ── Stage 8: Handle constants & helpers ───────────────────────────────────────

_HANDLE_SIZE = 8   # side length of each handle square in image-px

_HANDLE_CURSORS = {
    "tl": Qt.CursorShape.SizeFDiagCursor,
    "br": Qt.CursorShape.SizeFDiagCursor,
    "tr": Qt.CursorShape.SizeBDiagCursor,
    "bl": Qt.CursorShape.SizeBDiagCursor,
    "tc": Qt.CursorShape.SizeVerCursor,
    "bc": Qt.CursorShape.SizeVerCursor,
    "ml": Qt.CursorShape.SizeHorCursor,
    "mr": Qt.CursorShape.SizeHorCursor,
    "start": Qt.CursorShape.CrossCursor,   # line/arrow endpoints
    "end": Qt.CursorShape.CrossCursor,
}


def _endpoint_handles(start: QPoint, end: QPoint) -> dict[str, QRect]:
    """Return one handle per endpoint, leaving the shaft free for moving."""
    h = _HANDLE_SIZE // 2
    size = QSize(_HANDLE_SIZE, _HANDLE_SIZE)
    return {
        "end": QRect(end - QPoint(h, h), size),
        "start": QRect(start - QPoint(h, h), size),
    }


def _near_segment(pos: QPoint, start: QPoint, end: QPoint, margin: int) -> bool:
    """True if pos is within margin px of the segment from start to end."""
    dx, dy = end.x() - start.x(), end.y() - start.y()
    px, py = pos.x() - start.x(), pos.y() - start.y()
    length_sq = dx * dx + dy * dy
    t = max(0.0, min(1.0, (px * dx + py * dy) / length_sq)) if length_sq else 0.0
    return math.hypot(px - t * dx, py - t * dy) <= margin


def _make_handles(r: QRect) -> dict[str, QRect]:
    """Return 8 handle rects centred on the edges/corners of r (image-space)."""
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


# ── Base class ────────────────────────────────────────────────────────────────

class AnnotationObject:
    """Abstract base for every drawable annotation element.

    Subclasses must implement:
        bounding_rect() → QRect     tightest bounding box in image px
        paint(p, selected)          draw using p (image-space transform active)
        move_by(dx, dy)             translate by (dx, dy) image px
        update_end(pos)             update live end-point during drag

    Stage 8 — optional overrides for resize handles:
        supports_resize() → bool
        _apply_rect(r)    — called by _resize_from_handles for box shapes
        _resize_from_handles(handle, origin_rect, delta) — custom for line/arrow
    """

    DEFAULT_COLOR  = QColor("#C0392B")
    DEFAULT_STROKE = 3

    def __init__(self) -> None:
        self.uid    = _next_id()
        self.color  = QColor(self.DEFAULT_COLOR)
        self.stroke = self.DEFAULT_STROKE

    # ── Abstract interface ────────────────────────────────────────────────

    def bounding_rect(self) -> QRect:
        raise NotImplementedError

    def paint(self, p: QPainter, selected: bool = False) -> None:
        raise NotImplementedError

    def move_by(self, dx: int, dy: int) -> None:
        raise NotImplementedError

    def update_end(self, pos: QPoint) -> None:
        raise NotImplementedError

    # ── Shared helpers ────────────────────────────────────────────────────

    def hit_test(self, pos: QPoint, margin: int = 8) -> bool:
        """True if pos is within margin pixels of the bounding rect."""
        return self.bounding_rect().adjusted(
            -margin, -margin, margin, margin
        ).contains(pos)

    def outline_hit(self, pos: QPoint, margin: int = 8) -> bool:
        """True if pos is near the visible edge, not merely inside the box."""
        return self.hit_test(pos, margin) and not self.bounding_rect().adjusted(
            margin, margin, -margin, -margin
        ).contains(pos)

    def has_geometry(self, minimum_size: int) -> bool:
        rect = self.bounding_rect()
        return rect.width() >= minimum_size and rect.height() >= minimum_size

    def _pen(self) -> QPen:
        return QPen(
            self.color, self.stroke,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )

    def _draw_selection_ring(self, p: QPainter, opacity: float = 1.0) -> None:
        r = self.bounding_rect().adjusted(-4, -4, 4, 4)
        p.save()
        p.setOpacity(opacity)
        p.setPen(QPen(QColor("#4fc3f7"), 1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        p.restore()

    # ── Stage 8: Resize handle API ────────────────────────────────────────

    def supports_resize(self) -> bool:
        """Return True if this object shows 8 resize handles when selected."""
        return True

    def begin_resize(self) -> None:
        """Capture endpoints once; subsequent drag deltas are cumulative."""
        if hasattr(self, "_start"):
            self._resize_start = QPoint(self._start)
            self._resize_end = QPoint(self._end)

    def get_handles(self) -> dict[str, QRect]:
        """Return 8 handle rects in image-pixel space (based on bounding rect)."""
        return _make_handles(self.bounding_rect().adjusted(-4, -4, 4, 4))

    def hit_handle(self, pos: QPoint, margin: int = 6) -> str | None:
        """Return handle key if pos is within margin px of a handle, else None."""
        if not self.supports_resize():
            return None
        # Keep room between the handles of small shapes so they can be moved.
        if self._handle_span() < 40:
            margin = 0
        for key, rect in self.get_handles().items():
            if rect.adjusted(-margin, -margin, margin, margin).contains(pos):
                return key
        return None

    def _handle_span(self) -> int:
        rect = self.bounding_rect()
        return min(rect.width(), rect.height())

    def _apply_rect(self, r: QRect) -> None:
        """Box shapes override this to store a new normalized rect."""
        pass

    def _resize_from_handles(
        self, handle: str, origin_rect: QRect, delta: QPoint
    ) -> None:
        """Apply a handle drag.  Default works for all box-based shapes."""
        r = origin_rect
        l, t, ri, b = r.left(), r.top(), r.right(), r.bottom()
        dx, dy = delta.x(), delta.y()
        if "l" in handle: l  += dx
        if "r" in handle: ri += dx
        if "t" in handle: t  += dy
        if "b" in handle: b  += dy
        self._apply_rect(QRect(QPoint(l, t), QPoint(ri, b)).normalized())

    def _draw_handles(self, p: QPainter) -> None:
        """Paint the blue handle squares (called inside paint() when selected)."""
        p.save()
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.setBrush(QBrush(QColor("#4fc3f7")))
        for rect in self.get_handles().values():
            p.drawRect(rect)
        p.restore()


# ── Concrete shape objects ────────────────────────────────────────────────────

class RectObject(AnnotationObject):
    """Hollow rectangle annotation."""

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _apply_rect(self, r: QRect) -> None:
        self._start = r.topLeft()
        self._end   = r.bottomRight()

    def paint(self, p: QPainter, selected: bool = False) -> None:
        p.save()
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.bounding_rect())
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)


class CircleObject(AnnotationObject):
    """Ellipse annotation (bounding-box → ellipse)."""

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _apply_rect(self, r: QRect) -> None:
        self._start = r.topLeft()
        self._end   = r.bottomRight()

    def paint(self, p: QPainter, selected: bool = False) -> None:
        p.save()
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(self.bounding_rect())
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)


class LineObject(AnnotationObject):
    """Straight line annotation."""

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)

    def has_geometry(self, minimum_size: int) -> bool:
        delta = self._end - self._start
        return max(abs(delta.x()), abs(delta.y())) >= minimum_size

    def outline_hit(self, pos: QPoint, margin: int = 8) -> bool:
        return _near_segment(pos, self._start, self._end, margin)

    def get_handles(self) -> dict[str, QRect]:
        return _endpoint_handles(self._start, self._end)

    def _handle_span(self) -> int:
        delta = self._end - self._start
        return max(abs(delta.x()), abs(delta.y()))

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def paint(self, p: QPainter, selected: bool = False) -> None:
        p.save()
        p.setPen(self._pen())
        p.drawLine(self._start, self._end)
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)

    def _resize_from_handles(
        self, handle: str, origin_rect: QRect, delta: QPoint
    ) -> None:
        """Each handle drags its own endpoint."""
        if handle == "start":
            self._start = self._resize_start + delta
        else:
            self._end = self._resize_end + delta


class ArrowObject(AnnotationObject):
    """Directed arrow annotation with a filled triangular head."""

    _HEAD_LEN   = 18   # arrowhead length in image px
    _HEAD_ANGLE = 25   # half-angle of the head in degrees

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)

    def has_geometry(self, minimum_size: int) -> bool:
        delta = self._end - self._start
        return max(abs(delta.x()), abs(delta.y())) >= minimum_size

    def outline_hit(self, pos: QPoint, margin: int = 8) -> bool:
        return _near_segment(pos, self._start, self._end, margin)

    def get_handles(self) -> dict[str, QRect]:
        return _endpoint_handles(self._start, self._end)

    def _handle_span(self) -> int:
        delta = self._end - self._start
        return max(abs(delta.x()), abs(delta.y()))

    def bounding_rect(self) -> QRect:
        pad = self._HEAD_LEN + 4
        return QRect(self._start, self._end).normalized().adjusted(
            -pad, -pad, pad, pad
        )

    def paint(self, p: QPainter, selected: bool = False) -> None:
        if self._start == self._end:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Compute arrowhead geometry first so we can stop the shaft before the tip
        dx = self._end.x() - self._start.x()
        dy = self._end.y() - self._start.y()
        angle = math.atan2(dy, dx)
        a = math.radians(self._HEAD_ANGLE)
        L = self._HEAD_LEN

        wing1 = QPointF(
            self._end.x() - L * math.cos(angle - a),
            self._end.y() - L * math.sin(angle - a),
        )
        wing2 = QPointF(
            self._end.x() - L * math.cos(angle + a),
            self._end.y() - L * math.sin(angle + a),
        )

        # The shaft stops at the midpoint between the wings (base of arrowhead)
        # so that the RoundCap doesn't create a visible circle at the tip.
        shaft_end = QPointF(
            (wing1.x() + wing2.x()) / 2,
            (wing1.y() + wing2.y()) / 2,
        )

        # Shaft — drawn with FlatCap so no circular blobs at endpoints
        pen = QPen(
            self.color, self.stroke,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.FlatCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        p.setPen(pen)
        p.drawLine(QPointF(self._start), shaft_end)

        # Filled arrowhead
        tip = QPointF(self._end)
        head = QPolygonF([tip, wing1, wing2])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.color))
        p.drawPolygon(head)

        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)

    def _resize_from_handles(
        self, handle: str, origin_rect: QRect, delta: QPoint
    ) -> None:
        """Each handle drags its own endpoint: tail or head."""
        if handle == "start":
            self._start = self._resize_start + delta
        else:
            self._end = self._resize_end + delta


class FreehandObject(AnnotationObject):
    """Continuous freehand / pen stroke stored as a smooth QPainterPath.

    Points are stored as QPointF for sub-pixel precision.  The path is
    built from quadratic Bezier segments (midpoint control-point smoothing)
    which eliminates the angular / pixelated look of straight line segments.
    """

    def __init__(self, start: QPoint) -> None:
        super().__init__()
        self._pts: list[QPointF] = [QPointF(start)]
        self._bbox = QRect(start, QSize(1, 1))
        self._path: QPainterPath | None = None  # rebuilt lazily on add_point

    def supports_resize(self) -> bool:
        return False   # Freehand strokes: move only, no resize handles

    def add_point(self, pt: QPoint) -> None:
        if self._pts[-1] == QPointF(pt):
            return
        self._pts.append(QPointF(pt))
        # Expand integer bbox for hit-testing
        self._bbox = self._bbox.united(QRect(pt, QSize(1, 1)))
        self._path = None  # invalidate cached path

    def _build_path(self) -> QPainterPath:
        """Smooth quadratic Bezier path through all recorded points.

        For each consecutive triple (prev, cur, next) we draw a quadratic
        from the midpoint of (prev→cur) to the midpoint of (cur→next) using
        `cur` as the control point.  This guarantees C1 continuity and
        produces a visually smooth stroke without external libraries.
        """
        pts = self._pts
        path = QPainterPath(pts[0])
        if len(pts) == 2:  # pragma: no branch
            path.lineTo(pts[1])
            return path
        # First segment: start → midpoint(0,1)
        mid0 = QPointF((pts[0].x() + pts[1].x()) / 2,
                       (pts[0].y() + pts[1].y()) / 2)
        path.lineTo(mid0)
        for i in range(1, len(pts) - 1):
            mid_next = QPointF((pts[i].x() + pts[i + 1].x()) / 2,
                               (pts[i].y() + pts[i + 1].y()) / 2)
            path.quadTo(pts[i], mid_next)
        # Last segment: last mid → final point
        path.lineTo(pts[-1])
        return path

    def bounding_rect(self) -> QRect:
        pad = self.stroke + 2
        return self._bbox.adjusted(-pad, -pad, pad, pad)

    def has_geometry(self, minimum_size: int) -> bool:
        return len(self._pts) > 1

    def paint(self, p: QPainter, selected: bool = False) -> None:
        if len(self._pts) < 2:
            return
        if self._path is None:
            self._path = self._build_path()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(self._path)
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            # No resize handles for freehand strokes

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPointF(dx, dy)
        self._pts  = [pt + delta for pt in self._pts]
        self._bbox.translate(dx, dy)
        self._path = None  # invalidate

    def update_end(self, pos: QPoint) -> None:
        self.add_point(pos)


# ── Stage 6: Text object ──────────────────────────────────────────────────────

class TextObject(AnnotationObject):
    """Text label placed at a point in image-pixel space.

    The font size is stored in image-pixel units.  Because the canvas applies
    a scale transform, the text appears proportionally in the editor and
    exports at the same relative size in the final PNG.

    ``text`` may contain explicit line breaks.
    """

    DEFAULT_FONT_SIZE = 20   # image-pixel font size

    def __init__(
        self,
        pos: QPoint,
        text: str = "",
        font_size: int = DEFAULT_FONT_SIZE,
    ) -> None:
        super().__init__()
        self._pos      = QPoint(pos)
        self.text      = text
        self.font_size = font_size
        self._font     = QFont("Segoe UI", font_size)
        self._font.setPixelSize(font_size)
        self._font.setWeight(QFont.Weight.Bold)

    def supports_resize(self) -> bool:
        return False   # Text: move only, no resize handles

    # ── Geometry ──────────────────────────────────────────────────────────

    def bounding_rect(self) -> QRect:
        """Measure the same unwrapped text layout used by the painter."""
        size = QFontMetrics(self._font).size(Qt.TextFlag.TextExpandTabs, self.text)
        return QRect(self._pos, size.expandedTo(QSize(60, self.font_size + 8)))

    # ── Paint ─────────────────────────────────────────────────────────────

    def paint(self, p: QPainter, selected: bool = False) -> None:
        if not self.text:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self._font)
        rect = self.bounding_rect()
        flags = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextExpandTabs

        # Drop shadow for readability on any background
        p.setPen(QPen(QColor(0, 0, 0, 160)))
        p.drawText(
            rect.translated(1, 1),
            flags,
            self.text,
        )

        # Main text in accent colour
        p.setPen(QPen(self.color))
        p.drawText(
            rect,
            flags,
            self.text,
        )
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            # No resize handles for text objects

    # ── Interaction ───────────────────────────────────────────────────────

    def move_by(self, dx: int, dy: int) -> None:
        self._pos += QPoint(dx, dy)

    def outline_hit(self, pos: QPoint, margin: int = 8) -> bool:
        return self.hit_test(pos, margin)

    def update_end(self, pos: QPoint) -> None:
        pass   # text objects have no second endpoint



class BlurObject(AnnotationObject):
    """Blurred / pixelated rectangular region drawn over the screenshot.

    The blurred tile is generated on demand and reused until the rectangle changes.

    ``source_pixmap`` is the full captured image in image-logical px (with DPR
    already stamped).  It is stored as a read-only reference.
    """

    BLUR_RADIUS = 14

    def __init__(
        self,
        source_pixmap: QPixmap,
        start: QPoint,
        end: QPoint,
    ) -> None:
        super().__init__()
        self._source = source_pixmap
        self._start  = QPoint(start)
        self._end    = QPoint(end)
        self._tile: QPixmap | None = None
        self._tile_rect = QRectF()
        self._tile_dirty = True

    # ── Internal ──────────────────────────────────────────────────────────

    def _invalidate_tile(self) -> None:
        self._tile = None
        self._tile_dirty = True

    def _bake(self) -> None:
        """Generate the blurred tile for the current logical rect."""
        self._tile_dirty = False
        r = self.bounding_rect()
        if r.width() < 4 or r.height() < 4:
            self._tile = None
            return
        dpr = self._source.devicePixelRatio()
        bounds = QRect(0, 0, self._source.width(), self._source.height())
        phys = physical_rect(r, dpr).intersected(bounds)
        if phys.isEmpty():
            self._tile = None
            return
        self._tile = _pillow_blur(self._source, phys, radius=round(self.BLUR_RADIUS * dpr))
        self._tile_rect = QRectF(
            phys.x() / dpr, phys.y() / dpr, phys.width() / dpr, phys.height() / dpr
        )

    # ── Geometry ──────────────────────────────────────────────────────────

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _apply_rect(self, r: QRect) -> None:
        self._start = r.topLeft()
        self._end   = r.bottomRight()
        self._invalidate_tile()

    # ── Paint ─────────────────────────────────────────────────────────────

    def paint(self, p: QPainter, selected: bool = False) -> None:
        r = self.bounding_rect()
        if r.width() < 1 or r.height() < 1:
            return
        if self._tile_dirty:
            self._bake()
        p.save()
        if self._tile and not self._tile.isNull():
            p.setClipRect(r)
            p.drawPixmap(
                self._tile_rect, self._tile,
                QRectF(0, 0, self._tile.width(), self._tile.height()),
            )
        else:
            # Ultimate fallback: opaque dark fill so something visible appears
            p.fillRect(r, QColor(0, 0, 0, 255))
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    # ── Interaction ───────────────────────────────────────────────────────

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta
        self._invalidate_tile()

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)
        self._invalidate_tile()


# ── Stage 7: Highlight object ─────────────────────────────────────────────────

class HighlightObject(AnnotationObject):
    """Semi-transparent amber rectangle to emphasise a UI area.

    The highlight is rendered as a filled rect with ~40 % opacity so the
    underlying screenshot content remains readable.
    """

    # Warm amber, 40 % opacity
    _HIGHLIGHT_COLOR = QColor(255, 214, 0, 100)

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)
        self.color  = QColor(self._HIGHLIGHT_COLOR)

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _apply_rect(self, r: QRect) -> None:
        self._start = r.topLeft()
        self._end   = r.bottomRight()

    def paint(self, p: QPainter, selected: bool = False) -> None:
        r = self.bounding_rect()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.color))
        p.drawRect(r)
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)
