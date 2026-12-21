import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from devshot.utils import linux_shortcut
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

        screenshot = self.home / "Pictures/Devshot/session.png"
        screenshot.parent.mkdir(parents=True)
        screenshot.write_bytes(b"saved image")
        manager.uninstall()
        self.assertFalse(manager.folder.exists())
        self.assertFalse(menu.exists())
        self.assertFalse(desktop.exists())
        self.assertFalse((manager.autostart / "devshot.desktop").exists())
        self.assertEqual(screenshot.read_bytes(), b"saved image")

    def test_new_version_replaces_old_files_in_place(self):
        self.manager.install(self.bundle)
        self.manager.set_start_at_login(True)
        (self.manager.folder / "stale-library.so").write_bytes(b"old")
        (self.bundle / "Devshot").write_bytes(b"new application")
        with patch("devshot.utils.linux_install.__version__", "9.9.9"):
            self.manager.install(self.bundle)
        self.assertEqual(self.manager.executable.read_bytes(), b"new application")
        self.assertFalse((self.manager.folder / "stale-library.so").exists())
        self.assertEqual((self.manager.folder / ".devshot-install").read_text(encoding="utf-8").splitlines()[1], "9.9.9")
        self.assertTrue(self.manager.starts_at_login())
        leftovers = [p.name for p in self.manager.folder.parent.iterdir() if p.name.startswith(".devshot-install-")]
        self.assertEqual(leftovers, [])

    def test_incomplete_bundle_leaves_existing_install_untouched(self):
        self.manager.install(self.bundle)
        broken = self.home / "broken"
        broken.mkdir()
        with self.assertRaisesRegex(OSError, "incomplete"):
            self.manager.install(broken)
        self.assertEqual(self.manager.executable.read_bytes(), b"application")

    def test_failed_upgrade_restores_previous_version(self):
        self.manager.install(self.bundle)
        self.manager.set_start_at_login(True)
        menu = self.manager.applications / "devshot.desktop"
        menu.write_text("user's shortcut", encoding="utf-8")
        (self.bundle / "Devshot").write_bytes(b"new application")
        with self.assertRaisesRegex(OSError, "not managed"):
            self.manager.install(self.bundle)
        self.assertEqual(self.manager.executable.read_bytes(), b"application")
        self.assertEqual(menu.read_text(encoding="utf-8"), "user's shortcut")
        self.assertTrue(self.manager.starts_at_login())
        self.assertFalse(list(self.manager.folder.parent.glob(".devshot-install-*")))

    def test_failed_rollback_preserves_previous_version_for_recovery(self):
        self.manager.install(self.bundle)
        (self.bundle / "Devshot").write_bytes(b"new application")
        original_rename = Path.rename

        def rename(path, target):
            if path.name == "previous":
                raise OSError("could not restore")
            return original_rename(path, target)

        with patch.object(Path, "rename", rename), patch.object(
            LinuxInstallation, "_write_entry", side_effect=OSError("menu failure")
        ):
            with self.assertRaisesRegex(OSError, "Recovery files remain"):
                self.manager.install(self.bundle)
        backups = list(self.manager.folder.parent.glob(".devshot-install-*/previous/Devshot"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b"application")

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


class FakeGSettings:
    """In-memory stand-in for the gsettings command."""

    def __init__(self, custom=None, builtin=""):
        self.values = {("org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"): custom or "@as []"}
        self.builtin = builtin

    def __call__(self, *args):
        command, *rest = args
        if command == "get":
            schema, key = rest
            return self.values.get((schema, key), "''")
        if command == "set":
            schema, key, value = rest
            self.values[(schema, key)] = value
            return ""
        if command == "reset":
            self.values.pop(tuple(rest), None)
            return ""
        if command == "list-recursively":
            return self.builtin if rest[0] == "org.gnome.desktop.wm.keybindings" else ""
        raise AssertionError(args)


class GnomeShortcutTests(unittest.TestCase):
    COMMAND = "/home/u/.local/share/devshot/Devshot --capture"
    USER_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"

    def test_bind_keeps_user_shortcuts_and_unbind_removes_only_devshot(self):
        fake = FakeGSettings(custom=f"['{self.USER_PATH}']")
        with patch.object(linux_shortcut, "_gsettings", fake):
            self.assertFalse(linux_shortcut.is_bound(self.COMMAND))
            self.assertIsNone(linux_shortcut.conflict())
            linux_shortcut.bind(self.COMMAND)
            self.assertTrue(linux_shortcut.is_bound(self.COMMAND))
            paths = linux_shortcut._custom_paths()
            self.assertEqual(paths[0], self.USER_PATH)
            self.assertEqual(len(paths), 2)
            linux_shortcut.bind(self.COMMAND)  # Idempotent.
            self.assertEqual(len(linux_shortcut._custom_paths()), 2)
            linux_shortcut.unbind(self.COMMAND)
            self.assertEqual(linux_shortcut._custom_paths(), [self.USER_PATH])
            self.assertFalse(linux_shortcut.is_bound(self.COMMAND))

    def test_conflicts_are_reported(self):
        fake = FakeGSettings(custom=f"['{self.USER_PATH}']")
        fake.values[(f"{linux_shortcut._ENTRY_SCHEMA}:{self.USER_PATH}", "binding")] = "'<Primary><Alt>S'"
        fake.values[(f"{linux_shortcut._ENTRY_SCHEMA}:{self.USER_PATH}", "name")] = "'Notes'"
        with patch.object(linux_shortcut, "_gsettings", fake):
            self.assertIn("Notes", linux_shortcut.conflict())
        builtin = "org.gnome.desktop.wm.keybindings toggle-shaded ['<Control><Alt>s']"
        with patch.object(linux_shortcut, "_gsettings", FakeGSettings(builtin=builtin)):
            self.assertIn("toggle-shaded", linux_shortcut.conflict())

    def test_unbind_leaves_a_shortcut_pointing_elsewhere(self):
        fake = FakeGSettings()
        with patch.object(linux_shortcut, "_gsettings", fake):
            linux_shortcut.bind("/opt/other/Devshot --capture")
            linux_shortcut.unbind(self.COMMAND)
            self.assertTrue(linux_shortcut.is_bound("/opt/other/Devshot --capture"))

    def test_quoting_round_trips(self):
        tricky = "/home/o'neil/My Apps/Devshot --capture"
        fake = FakeGSettings()
        with patch.object(linux_shortcut, "_gsettings", fake):
            linux_shortcut.bind(tricky)
            self.assertTrue(linux_shortcut.is_bound(tricky))
