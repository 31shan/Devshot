"""Headless packaged-app check; never captures the desktop or changes clipboard."""

import sys

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPixmap

from devshot.core.objects import RectObject
from devshot.ui.canvas import AnnotationCanvas


def smoke_test() -> None:
    pixmap = QPixmap(80, 60)
    pixmap.fill(QColor("white"))
    canvas = AnnotationCanvas(pixmap)
    obj = RectObject(QPoint(10, 10), QPoint(40, 40))
    canvas._objects.append(obj)
    rendered = canvas.render_final()
    if rendered.isNull() or rendered.toImage() == pixmap.toImage():
        raise RuntimeError("Packaged Qt rendering failed.")
    if sys.platform.startswith("linux"):
        # Ensure the conditional Linux import and D-Bus Qt plugin are bundled.
        from devshot.core.portal import PortalCapture

        if PortalCapture.staticMetaObject.indexOfSlot("_response(uint,QVariantMap)") < 0:
            raise RuntimeError("Screenshot portal signal binding is unavailable.")
