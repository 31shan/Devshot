import tempfile
import unittest
from pathlib import Path

from devshot.utils.linux_install import LinuxInstallation


class LinuxInstallationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="devshot-install-test-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        data = self.home / "Data Directory"
        self.manager = LinuxInstallation(
            data / "devshot", data / "applications", self.home / "config/autostart",
            self.home / "Desktop",
        )
        self.manager.desktop.mkdir()
        self.bundle = self.home / "payload"
        (self.bundle / "_internal").mkdir(parents=True)
        (self.bundle / "Devshot").write_bytes(b"application")
        (self.bundle / "devshot.png").write_bytes(b"icon")

    def test_installs_shortcuts_autostarts_only_on_request_and_preserves_exports(self):
        manager = self.manager
        manager.install(self.bundle)
        menu = manager.applications / "devshot.desktop"
        desktop = manager.desktop / "devshot.desktop"
        self.assertEqual(manager.executable.read_bytes(), b"application")
        self.assertEqual(menu.read_bytes(), desktop.read_bytes())
        self.assertIn("Terminal=false", menu.read_text(encoding="utf-8"))
        self.assertFalse(manager.starts_at_login())

        manager.set_start_at_login(True)
        self.assertIn("--background", (manager.autostart / "devshot.desktop").read_text(encoding="utf-8"))
        self.assertTrue(manager.starts_at_login())
        manager.install(self.bundle)
        self.assertTrue(manager.starts_at_login())
        manager.set_start_at_login(False)
        self.assertFalse(manager.starts_at_login())
        manager.set_start_at_login(True)

        screenshot = self.home / "devshots/session.png"
        screenshot.parent.mkdir()
        screenshot.write_bytes(b"saved image")
        manager.uninstall()
        self.assertFalse(manager.folder.exists())
        self.assertFalse(menu.exists())
        self.assertFalse(desktop.exists())
        self.assertFalse((manager.autostart / "devshot.desktop").exists())
        self.assertEqual(screenshot.read_bytes(), b"saved image")

    def test_foreign_shortcut_is_preserved_and_install_rolls_back(self):
        self.manager.applications.mkdir(parents=True)
        menu = self.manager.applications / "devshot.desktop"
        menu.write_text("user's shortcut", encoding="utf-8")
        with self.assertRaisesRegex(OSError, "not managed"):
            self.manager.install(self.bundle)
        self.assertEqual(menu.read_text(encoding="utf-8"), "user's shortcut")
        self.assertFalse(self.manager.folder.exists())

    def test_foreign_folder_cannot_be_replaced_or_uninstalled(self):
        self.manager.folder.mkdir(parents=True)
        foreign = self.manager.folder / "user-file"
        foreign.write_bytes(b"user data")
        with self.assertRaises(OSError):
            self.manager.install(self.bundle)
        with self.assertRaises(OSError):
            self.manager.uninstall()
        self.assertEqual(foreign.read_bytes(), b"user data")
