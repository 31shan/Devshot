import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.support import APP, dispose, image
from PySide6.QtCore import QUrl
from PySide6.QtDBus import QDBusMessage, QDBusVariant

from devshot.core.portal import PortalCapture
from devshot.main import _quit_running_instance
from devshot.utils.hotkey import GlobalHotkeyManager
from devshot.utils.instance import AppInstance


class HotkeyTests(unittest.TestCase):
    def test_linux_does_not_register_raw_keyboard_hook(self):
        manager = GlobalHotkeyManager()
        with patch("devshot.utils.hotkey.sys.platform", "linux"):
            self.assertFalse(manager.register())
        self.assertFalse(manager._registered)

    @unittest.skipUnless(sys.platform == "win32", "Windows hotkey API")
    def test_windows_registers_and_releases_without_a_keyboard_hook(self):
        manager = GlobalHotkeyManager()
        if not manager.register():
            self.skipTest("Ctrl+Alt+S is owned by another program on this machine")
        self.assertTrue(manager._registered)
        manager.unregister()
        self.assertFalse(manager._registered)
        self.assertTrue(manager.register())  # Released keys can be registered again.
        manager.unregister()

    def test_repeated_windows_callback_is_debounced(self):
        manager = GlobalHotkeyManager()
        received = []
        manager.activated.connect(lambda: received.append(True))
        with patch("devshot.utils.hotkey.time.monotonic", side_effect=[1.0, 1.1, 1.4]):
            manager._on_hotkey()
            manager._on_hotkey()
            manager._on_hotkey()
        self.assertEqual(len(received), 2)


class PortalTests(unittest.TestCase):
    def setUp(self):
        with patch("devshot.core.portal.QDBusConnection") as connection:
            self.portal = PortalCapture()
        self.portal._bus = MagicMock()

    def tearDown(self):
        self.portal.cancel()
        dispose(self.portal)

    def test_cancelled_request_is_not_an_error(self):
        cancelled, failed = [], []
        self.portal.cancelled.connect(lambda: cancelled.append(True))
        self.portal.failed.connect(failed.append)
        self.portal._response(1, {})
        self.assertEqual(cancelled, [True])
        self.assertEqual(failed, [])

    def test_portal_uri_is_decoded_and_loaded_at_physical_resolution(self):
        received = []
        self.portal.captured.connect(received.append)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image with spaces.png"
            image().save(str(path))
            self.portal._response(0, {"uri": QDBusVariant(QUrl.fromLocalFile(str(path)).toString())})
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].width(), 200)
        self.assertEqual(received[0].devicePixelRatio(), 1.0)

    def test_missing_image_reports_failure(self):
        failed = []
        self.portal.failed.connect(failed.append)
        self.portal._response(0, {"uri": "https://example.invalid/not-a-local-image"})
        self.assertEqual(len(failed), 1)

    def test_subscribe_precedes_request_and_options_are_variants(self):
        self.portal._bus.baseService.return_value = ":1.234"
        with patch("devshot.core.portal.QDBusPendingCallWatcher"):
            self.portal.start()
        self.assertIn("/request/1_234/devshot_", self.portal._handle)
        message = self.portal._bus.asyncCall.call_args.args[0]
        options = message.arguments()[1]
        self.assertTrue(options["interactive"].variant())
        self.assertTrue(self.portal._timer.isActive())

    def test_dbus_method_error_cleans_up(self):
        self.portal._handle = "/request/test"
        watcher = MagicMock()
        watcher.reply.return_value = QDBusMessage.createError("org.test.Error", "No portal")
        failed = []
        self.portal.failed.connect(failed.append)
        self.portal._requested(watcher)
        self.assertIn("No portal", failed[0])
        self.assertFalse(self.portal._handle)


class InstanceTests(unittest.TestCase):
    def test_upgrade_requires_running_instance_to_exit(self):
        with patch("devshot.main.AppInstance") as factory:
            instance = factory.return_value
            instance.start_or_forward.return_value = False
            instance.wait_until_free.return_value = False
            with self.assertRaisesRegex(OSError, "still running"):
                _quit_running_instance(APP, timeout=0.01)
            instance.close.assert_called_once()

    def test_upgrade_reports_unresponsive_instance(self):
        with patch("devshot.main.AppInstance") as factory:
            instance = factory.return_value
            instance.start_or_forward.side_effect = RuntimeError("not responding")
            with self.assertRaisesRegex(OSError, "Could not close"):
                _quit_running_instance(APP)
            instance.close.assert_called_once()

    def test_upgrade_can_continue_after_instance_exits(self):
        with patch("devshot.main.AppInstance") as factory:
            instance = factory.return_value
            instance.start_or_forward.return_value = False
            instance.wait_until_free.return_value = True
            _quit_running_instance(APP)
            instance.close.assert_called_once()

    def test_second_process_forwards_without_starting_a_second_instance(self):
        name = "devshot_test_" + uuid.uuid4().hex
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        owner = AppInstance(name=name, folder=Path(temporary.name))
        received = []
        owner.command_received.connect(received.append)
        child = None
        try:
            self.assertTrue(owner.start_or_forward("show"))
            code = (
                "from PySide6.QtCore import QCoreApplication; "
                "from devshot.utils.instance import AppInstance; "
                "from pathlib import Path; "
                "app=QCoreApplication([]); "
                f"instance=AppInstance(name={name!r}, folder=Path({temporary.name!r})); "
                "assert not instance.start_or_forward('capture')"
            )
            child = subprocess.Popen([sys.executable, "-B", "-c", code],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and (child.poll() is None or not received):
                APP.processEvents()
                time.sleep(0.01)
            stdout, stderr = child.communicate(timeout=2)
            self.assertEqual(child.returncode, 0, stderr.decode(errors="replace"))
            self.assertEqual(received, ["capture"])
        finally:
            if child is not None and child.poll() is None:
                child.kill()
                child.wait()
            owner.close()
            dispose(owner)
