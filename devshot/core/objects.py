"""Annotation object data model — Stages 4, 5, 6, 7 & 8.

All AnnotationObject subclasses store their geometry in **image-pixel space**
— the logical coordinate system of the cropped QPixmap (physical_px / DPR).

Why this matters
----------------
The AnnotationCanvas applies a translate + scale QPainter transform so every
object's paint() call works in image coords without modification.  When we
render the final export we paint at scale=1 directly onto a copy of the
pixmap — no coordinate remapping is needed.

Coordinate example (DPR = 1.5, captured region = 500 × 400 logical px):
  Pixmap physical size : 750 × 600 px
  Image logical space  : 0..500 × 0..400  ← objects live here
  Canvas widget space  : varies by window size (canvas maps via _scale)

Stage 6 additions
-----------------
  TextObject  — text label placed at a point; rendered via QPainter.drawText.
                Font size is stored in image-pixel units so it exports at the
                correct scale.

Stage 7 additions
-----------------
  BlurObject  — pixelates / blurs a rectangular region using Pillow
                (GaussianBlur) with a Qt-only pixelation fallback.
                The blurred tile is pre-baked and cached for fast paint().
  HighlightObject — semi-transparent amber filled rectangle.

Stage 8 additions
-----------------
  Resize handle system on the base class:
    supports_resize()       → bool        whether this object has resize handles
    get_handles()           → dict        eight named handle rects in image-space
    hit_handle(pos)         → str | None  which handle key is under pos
    _resize_from_handles()  → None        update geometry from handle + delta
    _draw_handles()         → None        paint the 8 blue handle squares
  Box shapes (Rect, Circle, Blur, Highlight) implement _apply_rect().
  Arrow / Line override _resize_from_handles() to move endpoints.
  Freehand / Text override supports_resize() → False.
"""

from __future__ import annotations

import enum
import math

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygon,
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
}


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

    def _pen(self) -> QPen:
        return QPen(
            self.color, self.stroke,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )

    def _draw_selection_ring(self, p: QPainter) -> None:
        r = self.bounding_rect().adjusted(-4, -4, 4, 4)
        p.save()
        p.setPen(QPen(QColor("#4fc3f7"), 1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        p.restore()

    # ── Stage 8: Resize handle API ────────────────────────────────────────

    def supports_resize(self) -> bool:
        """Return True if this object shows 8 resize handles when selected."""
        return True

    def get_handles(self) -> dict[str, QRect]:
        """Return 8 handle rects in image-pixel space (based on bounding rect)."""
        return _make_handles(self.bounding_rect().adjusted(-4, -4, 4, 4))

    def hit_handle(self, pos: QPoint, margin: int = 6) -> str | None:
        """Return handle key if pos is within margin px of a handle, else None."""
        if not self.supports_resize():
            return None
        for key, rect in self.get_handles().items():
            if rect.adjusted(-margin, -margin, margin, margin).contains(pos):
                return key
        return None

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
        """Paint the 8 blue handle squares (called inside paint() when selected)."""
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
        """Lines: handles on the left side drag start; right side drags end."""
        if handle in ("tl", "bl", "ml"):
            self._start = self._start + delta
        elif handle in ("tr", "br", "mr"):
            self._end = self._end + delta
        elif handle == "tc":
            self._start = self._start + delta
        elif handle == "bc":
            self._end = self._end + delta


class ArrowObject(AnnotationObject):
    """Directed arrow annotation with a filled triangular head."""

    _HEAD_LEN   = 18   # arrowhead length in image px
    _HEAD_ANGLE = 25   # half-angle of the head in degrees

    def __init__(self, start: QPoint, end: QPoint) -> None:
        super().__init__()
        self._start = QPoint(start)
        self._end   = QPoint(end)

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
        """Arrow: left-side handles move tail; right-side handles move head."""
        if handle in ("tl", "bl", "ml", "tc"):
            self._start = self._start + delta
        else:
            self._end = self._end + delta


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
        # Freehand grows via add_point(); update_end() is unused but required
        pass


# ── Stage 6: Text object ──────────────────────────────────────────────────────

class TextObject(AnnotationObject):
    """Text label placed at a point in image-pixel space.

    The font size is stored in image-pixel units.  Because the canvas applies
    a scale transform, the text appears proportionally in the editor and
    exports at the same relative size in the final PNG.

    ``text`` may contain newlines; drawText with TextWordWrap handles them.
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
        self._font.setWeight(QFont.Weight.Bold)

    def supports_resize(self) -> bool:
        return False   # Text: move only, no resize handles

    # ── Geometry ──────────────────────────────────────────────────────────

    def bounding_rect(self) -> QRect:
        """Approximate bounding box based on text length."""
        if not self.text:
            return QRect(self._pos, QSize(60, self.font_size + 8))
        lines     = self.text.split("\n")
        max_chars = max(len(ln) for ln in lines)
        w = min(int(max_chars * self.font_size * 0.62), 600)
        h = len(lines) * (self.font_size + 4) + 8
        return QRect(self._pos, QSize(max(w, 60), max(h, self.font_size + 8)))

    # ── Paint ─────────────────────────────────────────────────────────────

    def paint(self, p: QPainter, selected: bool = False) -> None:
        if not self.text:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self._font)

        # Drop shadow for readability on any background
        p.setPen(QPen(QColor(0, 0, 0, 160)))
        p.drawText(
            self.bounding_rect().translated(1, 1),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            self.text,
        )

        # Main text in accent colour
        p.setPen(QPen(self.color))
        p.drawText(
            self.bounding_rect(),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            self.text,
        )
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            # No resize handles for text objects

    # ── Interaction ───────────────────────────────────────────────────────

    def move_by(self, dx: int, dy: int) -> None:
        self._pos += QPoint(dx, dy)

    def update_end(self, pos: QPoint) -> None:
        pass   # text objects have no second endpoint


# ── Stage 7 helpers ───────────────────────────────────────────────────────────

def _pixelate_fallback(pixmap: QPixmap, rect: QRect, block: int = 12) -> QPixmap:
    """Qt-only pixelation: shrink then expand without interpolation."""
    cropped = pixmap.copy(rect)
    if cropped.isNull():
        return QPixmap()
    tiny = cropped.scaled(
        max(1, rect.width() // block),
        max(1, rect.height() // block),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    result = tiny.scaled(
        rect.width(), rect.height(),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    return result


def _pillow_blur(pixmap: QPixmap, phys_rect: QRect, radius: int = 14) -> QPixmap:
    """Crop phys_rect from pixmap, apply Gaussian blur, return new QPixmap.

    ``phys_rect`` is in *physical* pixel coordinates (already multiplied by DPR).
    Falls back to _pixelate_fallback() if Pillow is unavailable.
    """
    if phys_rect.width() < 1 or phys_rect.height() < 1:
        return QPixmap()
    try:
        from PIL import Image, ImageFilter  # type: ignore[import]

        cropped_px = pixmap.copy(phys_rect)
        q_img = cropped_px.toImage().convertToFormat(
            QImage.Format.Format_RGBA8888
        )
        w, h = q_img.width(), q_img.height()
        ptr  = q_img.bits()            # memoryview
        pil  = Image.frombytes("RGBA", (w, h), bytes(ptr))
        blurred = pil.filter(ImageFilter.GaussianBlur(radius=radius))
        raw  = blurred.tobytes("raw", "RGBA")
        out  = QImage(raw, w, h, QImage.Format.Format_RGBA8888)
        px   = QPixmap.fromImage(out)
        px.setDevicePixelRatio(pixmap.devicePixelRatio())
        return px
    except Exception as exc:
        print(f"[blur] Pillow error ({exc}); using pixelation fallback.")
        return _pixelate_fallback(pixmap, phys_rect)


# ── Stage 7: Blur object ──────────────────────────────────────────────────────

class BlurObject(AnnotationObject):
    """Blurred / pixelated rectangular region drawn over the screenshot.

    The blurred tile is pre-baked from the source QPixmap at construction and
    re-baked whenever the rectangle changes.  This keeps paint() lightweight.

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
        self._bake()

    # ── Internal ──────────────────────────────────────────────────────────

    def _bake(self) -> None:
        """Pre-compute the blurred tile for the current logical rect."""
        r = self.bounding_rect()
        if r.width() < 4 or r.height() < 4:
            self._tile = None
            return
        dpr   = self._source.devicePixelRatio()
        phys  = QRect(
            int(r.x() * dpr), int(r.y() * dpr),
            int(r.width() * dpr), int(r.height() * dpr),
        )
        # Clamp to actual pixmap bounds
        bounds = QRect(0, 0, self._source.width(), self._source.height())
        phys   = phys.intersected(bounds)
        if phys.width() < 1 or phys.height() < 1:
            self._tile = None
            return
        self._tile = _pillow_blur(self._source, phys, radius=self.BLUR_RADIUS)

    # ── Geometry ──────────────────────────────────────────────────────────

    def bounding_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _apply_rect(self, r: QRect) -> None:
        self._start = r.topLeft()
        self._end   = r.bottomRight()
        self._bake()

    # ── Paint ─────────────────────────────────────────────────────────────

    def paint(self, p: QPainter, selected: bool = False) -> None:
        r = self.bounding_rect()
        if r.width() < 1 or r.height() < 1:
            return
        p.save()
        if self._tile and not self._tile.isNull():
            p.drawPixmap(
                r, self._tile,
                QRect(0, 0, self._tile.width(), self._tile.height()),
            )
        else:
            # Ultimate fallback: opaque dark fill so something visible appears
            p.fillRect(r, QColor(0, 0, 0, 180))
        p.restore()
        if selected:
            self._draw_selection_ring(p)
            self._draw_handles(p)

    # ── Interaction ───────────────────────────────────────────────────────

    def move_by(self, dx: int, dy: int) -> None:
        delta = QPoint(dx, dy)
        self._start += delta
        self._end   += delta
        self._bake()

    def update_end(self, pos: QPoint) -> None:
        self._end = QPoint(pos)
        self._bake()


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
