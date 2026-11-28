import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


def image(color="white", dpr=1.0):
    result = QPixmap(200, 160)
    result.fill(QColor(color))
    result.setDevicePixelRatio(dpr)
    return result


def dispose(widget):
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
