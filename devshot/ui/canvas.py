"""Annotation canvas — Stages 4, 5, 6, 7 & 8.

Displays the captured screenshot and handles all annotation drawing,
object selection, movement, and deletion.

Coordinate systems
------------------
 Image space : logical pixels of the grabbed QPixmap  (0..img_w × 0..img_h)
 Widget space : the canvas QWidget in logical screen pixels

_to_image() converts widget → image space before storing anything.

In paintEvent, we apply:
    p.translate(image_rect.topLeft())
    p.scale(_scale, _scale)
so all object.paint() calls work entirely in image space — the QPainter
transform does the mapping for us.

State machine
-------------
IDLE      ─── press on image, drawing tool ──→ DRAWING
DRAWING   ─── release (big enough)          ──→ SELECTED
DRAWING   ─── release (too small)           ──→ IDLE
SELECTED  ─── press on handle               ──→ RESIZING  (Stage 8)
SELECTED  ─── press on its outline         ──→ MOVING    (any tool but pen)
IDLE/SELECTED ─ Select tool, press object  ──→ MOVING
SELECTED  ─── press on empty area          ──→ IDLE
MOVING    ─── release                      ──→ SELECTED
RESIZING  ─── release                      ──→ SELECTED  (Stage 8)

Stage 6 text-tool notes (Gotcha #8)
------------------------------------
When the TEXT tool is active and the user clicks on the image:
  1. A QLineEdit overlay is shown at the widget-space click position.
  2. While this input is visible the Enter QShortcuts on EditorWindow are
     temporarily disabled so pressing Enter commits the text rather than
     saving/closing the editor.
  3. On commit (Enter or focus-loss) the typed string is baked into a
     TextObject and the QLineEdit is destroyed.
  4. Double-click anywhere on the image also activates the TEXT tool and
     opens the input at the click position.
"""

from __future__ import annotations

import enum

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLineEdit, QPushButton, QWidget

from devshot.core.history import AnnotationHistory

from devshot.core.objects import (
    AnnotationObject,
    ArrowObject,
    BlurObject,
    CircleObject,
    FreehandObject,
    HighlightObject,
    LineObject,
    RectObject,
    TextObject,
    ToolType,
    _HANDLE_CURSORS,   # Stage 8: cursor shapes per handle key
)


# ── Key → Tool ────────────────────────────────────────────────────────────────

_KEY_TOOL: dict[int, ToolType] = {
    Qt.Key.Key_V: ToolType.SELECT,
    Qt.Key.Key_A: ToolType.ARROW,
    Qt.Key.Key_R: ToolType.RECT,
    Qt.Key.Key_C: ToolType.CIRCLE,
    Qt.Key.Key_L: ToolType.LINE,
    Qt.Key.Key_F: ToolType.FREEHAND,
    Qt.Key.Key_T: ToolType.TEXT,
    Qt.Key.Key_B: ToolType.BLUR,
    Qt.Key.Key_H: ToolType.HIGHLIGHT,
}

_MIN_PIXELS = 4


# ── Canvas state ──────────────────────────────────────────────────────────────

class _State(enum.Enum):
    IDLE     = "idle"
    DRAWING  = "drawing"
    SELECTED = "selected"
    MOVING   = "moving"
    TEXTEDIT = "textedit"   # Stage 6: inline text input is open
    RESIZING = "resizing"   # Stage 8: dragging a resize handle


# ── Canvas widget ─────────────────────────────────────────────────────────────

class AnnotationCanvas(QWidget):
    """Annotation drawing surface.

    Signals:
        tool_changed(ToolType)      emitted whenever the active tool changes.
        text_input_active(bool)     True while the inline text editor is open
                                    (used by EditorWindow to pause Enter shortcut).
    """

    tool_changed      = Signal(object)   # ToolType
    text_input_active = Signal(bool)     # Stage 6
    history_changed   = Signal(bool, bool)   # can undo, can redo

    _BG     = QColor("#0f0f12")
    _SHADOW = QColor(0, 0, 0, 60)
    _FRAME  = QColor("#626273")

    def __init__(self, pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap   = pixmap
        self._objects:  list[AnnotationObject] = []
        self._history = AnnotationHistory()
        self._gesture_changed = False
        self._selected: AnnotationObject | None = None
        self._preview:  AnnotationObject | None = None  # live object during drag
        self._tool   = ToolType.RECT
        self._state  = _State.IDLE

        # Drag tracking (widget space)
        self._drag_start_w = QPoint()   # widget-space press position
        self._drag_start_i = QPoint()   # image-space press position

        # Stage 8: resize handle state
        self._active_handle: str | None = None  # e.g. "br", "tl", ...
        self._resize_origin: QRect = QRect()     # bounding rect snapshot at drag start

        # Layout cache — computed in _update_layout()
        self._image_rect = QRect()
        self._scale: float = 1.0
        self._actual_size = False   # True: 100% view, scrolled with the wheel
        self._pan = QPoint()        # offset from centre in the 100% view

        self._zoom_badge = QPushButton(self)
        self._zoom_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._zoom_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._zoom_badge.setStyleSheet(
            "QPushButton { background: #20202c; color: #b3b3c5;"
            " border: 1px solid #303040; border-radius: 6px;"
            " padding: 4px 10px; font-family: 'Segoe UI'; font-size: 11px; }"
            "QPushButton:hover { background: #37374a; color: #ffffff; }"
        )
        self._zoom_badge.clicked.connect(self.toggle_actual_size)

        # Stage 6: inline text input widget (created/destroyed per interaction)
        self._text_input: QLineEdit | None = None
        self._editing_object: TextObject | None = None

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ── Public API ────────────────────────────────────────────────────────

    def set_tool(self, tool: ToolType) -> None:
        self._tool = tool
        self._preview = None
        # A newly chosen drawing tool starts fresh, even over the last shape.
        if tool != ToolType.SELECT and self._state in (_State.SELECTED, _State.IDLE):
            self._selected = None
            self._state = _State.IDLE
        if self._state == _State.DRAWING:
            self._state = _State.IDLE
        # Committing an open text input when switching tools
        if self._state == _State.TEXTEDIT:
            self._commit_text()
        self.update()
        self.tool_changed.emit(tool)

    def current_tool(self) -> ToolType:
        return self._tool

    def objects(self) -> list[AnnotationObject]:
        return list(self._objects)

    def has_annotations(self) -> bool:
        return bool(self._objects or (self._text_input and self._text_input.text().strip()))

    def render_final(self) -> QPixmap:
        """Return the screenshot with all annotations baked in at full resolution.

        Objects are stored in image-logical-pixel coords.  A QPainter on a
        high-DPR QPixmap also works in logical coords, so paint() calls map
        1-to-1 without any transform — correct and crisp.
        """
        self._commit_text()
        result = self._pixmap.copy()          # preserves pixel data and DPR
        p = QPainter(result)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for obj in self._objects:
            obj.paint(p, selected=False)
        p.end()
        return result

    # ── Layout helpers ────────────────────────────────────────────────────

    def _update_layout(self) -> None:
        dpr   = self._pixmap.devicePixelRatio()
        img_w = self._pixmap.width()  / dpr
        img_h = self._pixmap.height() / dpr

        PAD = 80
        sx = max(1, self.width() - PAD) / max(img_w, 1)
        sy = max(1, self.height() - PAD) / max(img_h, 1)
        fit = min(sx, sy, 1.0)
        self._scale = 1.0 if self._actual_size else fit

        draw_w = max(1, round(img_w * self._scale))
        draw_h = max(1, round(img_h * self._scale))
        ox = (self.width()  - draw_w) // 2
        oy = (self.height() - draw_h) // 2
        if self._actual_size:
            # Allow scrolling until each image edge has a margin.
            max_x = max(0, (draw_w + PAD - self.width() + 1) // 2)
            max_y = max(0, (draw_h + PAD - self.height() + 1) // 2)
            self._pan = QPoint(
                max(-max_x, min(max_x, self._pan.x())),
                max(-max_y, min(max_y, self._pan.y())),
            )
            ox += self._pan.x()
            oy += self._pan.y()
        self._image_rect = QRect(ox, oy, draw_w, draw_h)

        size = f"{self._pixmap.width()} × {self._pixmap.height()}"
        if self._actual_size:
            text = "100% actual pixels · scroll to move · click to fit (Ctrl+1)"
        elif fit < 1.0:
            text = (f"Preview shrunk to {round(fit * 100)}% · exports full quality {size}"
                    " · click for 100% (Ctrl+1)")
        else:
            text = f"100% · exports full quality {size}"
        self._zoom_badge.setText(text)
        self._zoom_badge.setEnabled(self._actual_size or fit < 1.0)
        self._zoom_badge.adjustSize()
        self._zoom_badge.move(
            max(0, (self.width() - self._zoom_badge.width()) // 2),
            self.height() - self._zoom_badge.height() - 6,
        )

    def toggle_actual_size(self) -> None:
        """Switch between fitting the window and showing exact pixels."""
        self._actual_size = not self._actual_size
        self._pan = QPoint()
        self._refresh_layout()

    def _refresh_layout(self) -> None:
        self._update_layout()
        # Reposition any open text input to stay within the new geometry
        if self._text_input is not None:
            wpos = self._to_widget(getattr(self, "_pending_text_ipos", QPoint(0, 0)))
            inp_w, inp_h = 360, 36
            x = min(wpos.x(), self.width()  - inp_w - 4)
            y = max(wpos.y() - inp_h - 6, 2)
            self._text_input.setGeometry(x, y, inp_w, inp_h)
        self.update()

    def wheelEvent(self, event) -> None:
        if not self._actual_size:
            super().wheelEvent(event)
            return
        delta = event.pixelDelta()
        if delta.isNull():
            delta = event.angleDelta() / 2
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and not delta.x():
            delta = QPoint(delta.y(), 0)
        self._pan += delta
        self._refresh_layout()
        event.accept()

    def _to_image(self, pos: QPoint) -> QPoint:
        """Widget-space point → image-space point."""
        s = self._scale
        if s == 0:
            return pos
        return QPoint(
            int((pos.x() - self._image_rect.x()) / s),
            int((pos.y() - self._image_rect.y()) / s),
        )

    def _to_widget(self, ipos: QPoint) -> QPoint:
        """Image-space point → widget-space point."""
        return QPoint(
            int(ipos.x() * self._scale + self._image_rect.x()),
            int(ipos.y() * self._scale + self._image_rect.y()),
        )

    def _on_image(self, pos: QPoint) -> bool:
        """True if widget-space pos is inside the displayed image area."""
        return self._image_rect.contains(pos)

    def _update_cursor(self, ipos: QPoint) -> None:
        """Stage 8: update mouse cursor based on what is under ipos (image-space)."""
        if self._state in (_State.IDLE, _State.SELECTED):
            target, handle = self._grab_target(ipos)
            if handle:
                self.setCursor(_HANDLE_CURSORS[handle])
                return
            if target is not None:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
        self.unsetCursor()

    def _editable_selection(self) -> AnnotationObject | None:
        """Selected object that shows its box and can be dragged right now.

        The pen is excluded so consecutive strokes, such as handwriting, can
        start next to each other without grabbing the previous one.
        """
        return None if self._tool == ToolType.FREEHAND else self._selected

    def _grab_target(self, ipos: QPoint) -> tuple[AnnotationObject | None, str | None]:
        """Object a press at ipos would drag, plus the resize handle if any."""
        selected = self._editable_selection()
        if selected is not None:
            handle = selected.hit_handle(ipos)
            if handle:
                return selected, handle
        if self._tool == ToolType.SELECT:
            return self._top_object_at(ipos), None
        # Drawing tools only grab the outline, so the inside stays drawable.
        if selected is not None and selected.outline_hit(ipos):
            return selected, None
        return None, None

    # ── Object factory ────────────────────────────────────────────────────

    def _make_object(self, start: QPoint, end: QPoint) -> AnnotationObject | None:
        match self._tool:
            case ToolType.RECT:
                return RectObject(start, end)
            case ToolType.CIRCLE:
                return CircleObject(start, end)
            case ToolType.ARROW:
                return ArrowObject(start, end)
            case ToolType.LINE:
                return LineObject(start, end)
            case ToolType.BLUR:
                return BlurObject(self._pixmap, start, end)
            case ToolType.HIGHLIGHT:
                return HighlightObject(start, end)
            case _:
                return None   # TEXT handled separately; FREEHAND handled by caller

    def _top_object_at(self, ipos: QPoint) -> AnnotationObject | None:
        """Return the topmost object at ipos, preferring visible outlines."""
        for obj in reversed(self._objects):
            if obj.outline_hit(ipos):
                return obj
        for obj in reversed(self._objects):
            if obj.hit_test(ipos):
                return obj
        return None

    # ── Stage 6: Inline text input ────────────────────────────────────────

    def _open_text_input(self, wpos: QPoint, ipos: QPoint) -> None:
        """Spawn a QLineEdit overlay at wpos; commit on Enter or focus-loss."""
        # If one is already open, commit it first
        if self._text_input is not None:
            self._commit_text()

        self._pending_text_ipos = ipos   # image-space anchor for the TextObject

        inp = QLineEdit(self)
        inp.installEventFilter(self)
        inp.setPlaceholderText("Type and press Enter…")

        # Style: dark pill matching the design language
        inp.setStyleSheet(
            "QLineEdit {"
            "  background: #1e1e2e;"
            "  color: #e8e8f0;"
            "  border: 2px solid #C0392B;"
            "  border-radius: 6px;"
            "  padding: 4px 8px;"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            "  font-weight: 600;"
            "}"
        )

        # Position: left-align to click, slightly above
        inp_w, inp_h = 360, 36
        x = min(wpos.x(), self.width()  - inp_w - 4)
        y = max(wpos.y() - inp_h - 6,  2)
        inp.setGeometry(x, y, inp_w, inp_h)
        inp.show()
        inp.setFocus()

        self._text_input = inp
        if self._editing_object is not None:
            inp.setText(self._editing_object.text)
            inp.selectAll()
        self._state      = _State.TEXTEDIT

        # Notify EditorWindow to pause its Enter shortcut (Gotcha #8)
        self.text_input_active.emit(True)

        # Commit on Enter (returnPressed) or when the widget loses focus
        inp.returnPressed.connect(self._commit_text)
        inp.editingFinished.connect(self._on_text_editing_finished)

    def _on_text_editing_finished(self) -> None:
        """Called on both Enter and focus-loss — guard against double commit."""
        if self._text_input is not None:
            self._commit_text()

    def _commit_text(self) -> None:
        """Bake the typed text into a TextObject and clean up the QLineEdit."""
        if self._text_input is None:
            return

        text = self._text_input.text().strip()
        ipos = getattr(self, "_pending_text_ipos", QPoint(0, 0))

        # Disconnect to prevent _on_text_editing_finished re-entry
        try:
            self._text_input.returnPressed.disconnect(self._commit_text)
            self._text_input.editingFinished.disconnect(self._on_text_editing_finished)
        except RuntimeError:
            pass  # already disconnected

        self._text_input.hide()
        self._text_input.deleteLater()
        self._text_input = None

        # Restore normal state
        self._state = _State.IDLE
        self.text_input_active.emit(False)   # re-enable Enter shortcut in editor

        if self._editing_object is not None:
            obj = self._editing_object
            if text and text != obj.text:
                obj.text = text
                self._record()
            self._selected = obj
            self._state = _State.SELECTED
            self._editing_object = None
        elif text:
            obj = TextObject(ipos, text)
            self._objects.append(obj)
            self._record()
            self._selected = obj
            self._state    = _State.SELECTED

        self.setFocus()
        self.update()

    def eventFilter(self, watched, event) -> bool:
        if watched is self._text_input and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                # Cancel typing without also deselecting or closing the editor.
                watched.setText("")
                self._commit_text()
                return True
        return super().eventFilter(watched, event)

    def _record(self) -> None:
        self._history.record(self._objects)
        self._emit_history()

    def _emit_history(self) -> None:
        self.history_changed.emit(self._history.can_undo, self._history.can_redo)

    def undo(self) -> None:
        self._restore_history(False)

    def redo(self) -> None:
        self._restore_history(True)

    def _restore_history(self, redo: bool) -> None:
        self._commit_text()
        objects = self._history.redo() if redo else self._history.undo()
        if objects is not None:
            self._objects = objects
            self._selected = self._preview = None
            self._state = _State.IDLE
            self._emit_history()
            self.update()

    # ── Mouse events ──────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return

        # If a text input is open, commit it and let the press through
        if self._state == _State.TEXTEDIT:
            self._commit_text()
            return

        self.setFocus()

        wpos = event.position().toPoint()
        ipos = self._to_image(wpos)

        # Grab first: handles may extend past the image edge.
        target, handle = self._grab_target(ipos)
        if target is not None:
            self._selected = target
            self._gesture_changed = False
            self._drag_start_w = wpos
            self._drag_start_i = ipos
            if handle:
                target.begin_resize()
                self._active_handle = handle
                self._resize_origin = target.bounding_rect()
                self._state = _State.RESIZING
            else:
                self._state = _State.MOVING
            self.update()
            return

        if not self._on_image(wpos) or self._tool == ToolType.SELECT:
            self._selected = None
            self._state    = _State.IDLE
            self.update()
            return

        # Drawing tools can start a new annotation anywhere else on the image.
        self._selected = None
        # ── TEXT tool: open inline input instead of drawing ───────────────
        if self._tool == ToolType.TEXT:
            self._open_text_input(wpos, ipos)
            return

        # Start drawing a new object
        if self._tool == ToolType.FREEHAND:
            self._preview = FreehandObject(ipos)
            self._state   = _State.DRAWING
        else:
            self._preview = self._make_object(ipos, ipos)
            self._state   = _State.DRAWING if self._preview else _State.IDLE

        self._drag_start_w = wpos
        self._drag_start_i = ipos
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-click anywhere on the image → activate TEXT tool and start input."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        wpos = event.position().toPoint()
        if not self._on_image(wpos):
            return
        # Switch to text tool silently (no toolbar emission needed here;
        # we emit tool_changed so the toolbar stays in sync)
        if self._tool != ToolType.TEXT:
            self._tool = ToolType.TEXT
            self.tool_changed.emit(ToolType.TEXT)
        ipos = self._to_image(wpos)
        hit = self._top_object_at(ipos)
        self._editing_object = hit if isinstance(hit, TextObject) else None
        if self._editing_object is not None:
            ipos = QPoint(self._editing_object._pos)
        self._selected = None
        self._state    = _State.IDLE
        self._preview = None
        self._open_text_input(wpos, ipos)

    def mouseMoveEvent(self, event) -> None:
        wpos = event.position().toPoint()
        ipos = self._to_image(wpos)

        if self._state == _State.DRAWING and self._preview is not None:
            self._preview.update_end(ipos)
            self.update()

        elif self._state == _State.MOVING and self._selected is not None:
            # Rolling delta: move by the change since the last event
            prev_i = self._drag_start_i
            dx = ipos.x() - prev_i.x()
            dy = ipos.y() - prev_i.y()
            self._selected.move_by(dx, dy)
            self._gesture_changed |= bool(dx or dy)
            self._drag_start_i = ipos   # update origin for next delta
            self.update()

        elif self._state == _State.RESIZING and self._selected is not None:
            # Stage 8: pass cumulative delta from drag start to _resize_from_handles
            delta = ipos - self._drag_start_i
            self._selected._resize_from_handles(
                self._active_handle, self._resize_origin, delta
            )
            self._gesture_changed |= not delta.isNull()
            self.update()

        else:
            # Hover: update cursor based on what is under the pointer
            self._update_cursor(ipos)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self._state == _State.DRAWING and self._preview is not None:
            self._preview.update_end(self._to_image(event.position().toPoint()))
            if self._preview.has_geometry(_MIN_PIXELS):
                self._objects.append(self._preview)
                self._record()
                self._selected = self._preview
                self._state    = _State.SELECTED
            else:
                self._state = _State.IDLE
            self._preview = None
            self.update()

        elif self._state == _State.MOVING:
            if self._gesture_changed:
                self._record()
            self._state = _State.SELECTED
            self.update()

        elif self._state == _State.RESIZING:  # Stage 8
            if self._gesture_changed:
                self._record()
            self._active_handle = None
            self._state = _State.SELECTED
            self.update()

    # ── Keyboard events ───────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:
        key  = event.key()
        mods = event.modifiers()

        # Don't intercept anything while inline text input is active
        if self._state == _State.TEXTEDIT:
            super().keyPressEvent(event)
            return

        # Tool switching (no modifier)
        if key in _KEY_TOOL and not mods:
            self.set_tool(_KEY_TOOL[key])
            return

        # Delete selected object
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and not mods:
            if self._selected and self._selected in self._objects:
                self._objects.remove(self._selected)
                self._record()
                self._selected = None
                self._state    = _State.IDLE
                self.update()
            return

        # Escape: deselect first; if nothing to deselect → bubble to EditorWindow
        if key == Qt.Key.Key_Escape:
            if self._state in (_State.MOVING, _State.RESIZING) and self._gesture_changed:
                self._objects = self._history.current()
                self._active_handle = None
            if self._selected or self._state != _State.IDLE or self._preview:
                self._selected = None
                self._state    = _State.IDLE
                self._preview  = None
                self.update()
                return
            # Nothing to deselect — let the event propagate to close the editor
            event.ignore()
            return

        # Everything else bubbles up (Enter → editor, Ctrl+S → editor, etc.)
        super().keyPressEvent(event)

    # ── Resize / show ─────────────────────────────────────────────────────

    def resizeEvent(self, event) -> None:
        self._refresh_layout()
        super().resizeEvent(event)

    def showEvent(self, event) -> None:
        self._update_layout()
        super().showEvent(event)

    # ── Paint ─────────────────────────────────────────────────────────────

    def paintEvent(self, _) -> None:
        if not self._image_rect.isValid():
            self._update_layout()

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Antialiasing does not cover pixmaps; without this, small text in a
        # shrunken preview loses pixels and looks jagged.
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 1 — dark background
        p.fillRect(self.rect(), self._BG)

        # Paint the frame in widget coordinates to keep it thin at any zoom.
        shadow = self._image_rect.adjusted(4, 4, 4, 4)
        p.fillRect(shadow, self._SHADOW)
        p.setPen(QPen(self._FRAME, 1))
        p.drawRect(QRectF(self._image_rect).adjusted(-0.5, -0.5, 0.5, 0.5))

        # 3 — base screenshot (maps physical pixmap → logical image_rect)
        p.drawPixmap(
            self._image_rect,
            self._pixmap,
            QRect(0, 0, self._pixmap.width(), self._pixmap.height()),
        )

        # 4 — annotation layer in image-pixel coordinate space
        #     QPainter transform maps image px → widget px automatically.
        p.save()
        p.translate(self._image_rect.x(), self._image_rect.y())
        p.scale(self._scale, self._scale)

        editable = self._editable_selection()
        for obj in self._objects:
            obj.paint(p, selected=obj is editable)
            if self._tool == ToolType.SELECT and obj is not editable:
                obj._draw_selection_ring(p, opacity=0.55)

        if self._preview is not None:
            self._preview.paint(p, selected=False)

        p.restore()
        p.end()

