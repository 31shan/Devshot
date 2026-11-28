"""Run only inside an isolated test bus; never replace a real desktop portal."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from tests.support import APP, dispose, image
from PySide6.QtCore import ClassInfo, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusObjectPath, QDBusVariant

from devshot.core.portal import PortalCapture


@ClassInfo(**{"D-Bus Interface": "org.freedesktop.portal.Request"})
class FakeRequest(QObject):
    Response = Signal("uint", "QVariantMap")


@ClassInfo(**{"D-Bus Interface": "org.freedesktop.portal.Screenshot"})
class FakeScreenshot(QObject):
    def __init__(self, connection, uri):
        super().__init__()
        self.connection = connection
        self.uri = uri
        self.request = FakeRequest(self)
        self.interactive = False

    @Slot(str, "QVariantMap", result=QDBusObjectPath)
    def Screenshot(self, parent, options):
        token = options["handle_token"]
        token = token.variant() if isinstance(token, QDBusVariant) else token
        interactive = options["interactive"]
        self.interactive = interactive.variant() if isinstance(interactive, QDBusVariant) else interactive
        sender = QDBusConnection.sessionBus().baseService().lstrip(":").replace(".", "_")
        path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        self.connection.registerObject(path, self.request, QDBusConnection.RegisterOption.ExportAllSignals)
        QTimer.singleShot(30, lambda: self.request.Response.emit(0, {"uri": self.uri}))
        return QDBusObjectPath(path)


@unittest.skipUnless(os.environ.get("DEVSHOT_TEST_DBUS") == "1", "needs an isolated test D-Bus")
class PortalIntegrationTests(unittest.TestCase):
    def test_real_dbus_options_reply_and_response_signal(self):
        bus = QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, "devshot-test-service")
        self.assertTrue(bus.isConnected())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "portal shot.png"
            image("red").save(str(path))
            service = FakeScreenshot(bus, QUrl.fromLocalFile(str(path)).toString())
            portal = PortalCapture()
            received, errors = [], []
            portal.captured.connect(received.append)
            portal.failed.connect(errors.append)
            try:
                self.assertTrue(bus.registerService("org.freedesktop.portal.Desktop"))
                self.assertTrue(bus.registerObject("/org/freedesktop/portal/desktop", service,
                                                   QDBusConnection.RegisterOption.ExportAllSlots))
                portal.start()
                deadline = time.monotonic() + 6
                while not received and not errors and time.monotonic() < deadline:
                    APP.processEvents()
                    time.sleep(0.01)
                self.assertEqual(errors, [])
                self.assertEqual(len(received), 1, "Portal response was not delivered")
                self.assertTrue(service.interactive)
                self.assertEqual(received[0].toImage().pixelColor(0, 0).name(), "#ff0000")
            finally:
                portal.cancel()
                bus.unregisterObject("/org/freedesktop/portal/desktop",
                                     QDBusConnection.UnregisterMode.UnregisterTree)
                bus.unregisterService("org.freedesktop.portal.Desktop")
                dispose(portal)
                dispose(service)
                QDBusConnection.disconnectFromBus("devshot-test-service")
