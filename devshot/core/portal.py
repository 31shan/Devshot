"""Asynchronous Linux screenshot portal (Wayland permission/selection UI)."""

import uuid

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot, SLOT
from PySide6.QtDBus import (
    QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusVariant,
)
from PySide6.QtGui import QPixmap

_SERVICE = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_REQUEST = "org.freedesktop.portal.Request"


class PortalCapture(QObject):
    """Request user-approved capture without blocking the Qt event loop."""

    captured = Signal(QPixmap)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._bus = QDBusConnection.sessionBus()
        self._handle = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._timeout)

    def start(self) -> None:
        if not self._bus.isConnected():
            self.failed.emit("No desktop session bus. Run Devshot inside your Linux desktop session.")
            return
        token = "devshot_" + uuid.uuid4().hex
        sender = self._bus.baseService().lstrip(":").replace(".", "_")
        self._subscribe(f"{_PATH}/request/{sender}/{token}")
        message = QDBusMessage.createMethodCall(
            _SERVICE, _PATH, "org.freedesktop.portal.Screenshot", "Screenshot"
        )
        message.setArguments(["", {
            "handle_token": QDBusVariant(token),
            "interactive": QDBusVariant(True),
            "modal": QDBusVariant(False),
        }])
        self._watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message), self)
        self._watcher.finished.connect(self._requested)
        self._timer.start(120000)

    def _subscribe(self, handle: str) -> None:
        self._handle = handle
        self._bus.connect(_SERVICE, handle, _REQUEST, "Response", self,
                          SLOT("_response(uint,QVariantMap)"))

    def _cleanup(self) -> None:
        self._timer.stop()
        if self._handle:
            self._bus.disconnect(_SERVICE, self._handle, _REQUEST, "Response", self,
                                 SLOT("_response(uint,QVariantMap)"))
            self._handle = ""

    @Slot(QDBusPendingCallWatcher)
    def _requested(self, watcher) -> None:
        reply = watcher.reply()
        watcher.deleteLater()
        if not self._handle:
            return  # Response may arrive before the method reply.
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            self._cleanup()
            self.failed.emit("Screenshot portal unavailable: " + reply.errorMessage())
        elif reply.arguments():
            handle = reply.arguments()[0]
            handle = handle.path() if hasattr(handle, "path") else str(handle)
            if handle != self._handle:
                self._cleanup()
                self._subscribe(handle)
                self._timer.start(120000)

    @Slot("uint", "QVariantMap")
    def _response(self, response: int, results: dict) -> None:
        self._cleanup()
        if response == 1:
            self.cancelled.emit()
            return
        if response != 0:
            self.failed.emit("The desktop could not complete the screenshot request.")
            return
        uri = results.get("uri", "")
        if isinstance(uri, QDBusVariant):
            uri = uri.variant()
        path = QUrl(str(uri)).toLocalFile()
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            self.failed.emit("The portal returned an unreadable screenshot.")
            return
        # Portal output is already a selected image in physical pixels.
        pixmap.setDevicePixelRatio(1.0)
        self.captured.emit(pixmap)

    def cancel(self) -> None:
        if self._handle:
            message = QDBusMessage.createMethodCall(_SERVICE, self._handle, _REQUEST, "Close")
            self._bus.asyncCall(message)
        self._cleanup()

    def _timeout(self) -> None:
        self.cancel()
        self.failed.emit("Screenshot request timed out. Try again from the launcher.")
