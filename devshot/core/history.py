"""Bounded annotation snapshots with shared source images and no render caches."""

from copy import copy

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QFont

from devshot.core.objects import BlurObject


def clone_objects(objects: list) -> list:
    result = []
    for obj in objects:
        cloned = copy(obj)
        for key, value in vars(obj).items():
            if isinstance(value, (QPoint, QPointF, QRect, QRectF, QColor, QFont)):
                setattr(cloned, key, type(value)(value))
            elif isinstance(value, list):
                setattr(cloned, key, [copy(item) for item in value])
        if isinstance(cloned, BlurObject):
            cloned._invalidate_tile()
        result.append(cloned)
    return result


class AnnotationHistory:
    """One entry per completed gesture, with a bounded undo depth."""

    def __init__(self, limit: int = 100) -> None:
        self._states: list[list] = [[]]
        self._index = 0
        self._limit = limit

    def record(self, objects: list) -> None:
        del self._states[self._index + 1:]
        self._states.append(clone_objects(objects))
        if len(self._states) > self._limit + 1:
            self._states.pop(0)
        self._index = len(self._states) - 1

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return self._index + 1 < len(self._states)

    def undo(self) -> list | None:
        if self._index == 0:
            return None
        self._index -= 1
        return clone_objects(self._states[self._index])

    def current(self) -> list:
        return clone_objects(self._states[self._index])

    def redo(self) -> list | None:
        if self._index + 1 == len(self._states):
            return None
        self._index += 1
        return clone_objects(self._states[self._index])
