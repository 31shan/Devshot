"""Per-user Linux package installation and freedesktop desktop entries."""

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from devshot import __version__

DESKTOP_ID = "devshot"
_ENTRY_NAME = DESKTOP_ID + ".desktop"
_ENTRY_OWNER = "X-Devshot-Managed=true"
_MARKER = ".devshot-install"
_INSTALL_ID = "Devshot per-user application"


def _xdg_home(env: str, fallback: str) -> Path:
    value = Path(os.environ.get(env, ""))
    return value if value.is_absolute() else Path.home() / fallback


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def _exec_path(path: Path) -> str:
    value = str(path)
    if "=" in value:
        raise OSError("Desktop launchers cannot use a Devshot installation path containing '='.")
    value = "".join("\\" + char if char in '"`$\\' else char for char in value)
    return '"' + _escape(value.replace("%", "%%")) + '"'


@dataclass(frozen=True)
class LinuxInstallation:
    folder: Path
    applications: Path
    autostart: Path
    desktop: Path | None = None

    @classmethod
    def for_user(cls) -> "LinuxInstallation":
        from PySide6.QtCore import QStandardPaths

        data = _xdg_home("XDG_DATA_HOME", ".local/share")
        config = _xdg_home("XDG_CONFIG_HOME", ".config")
        path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        desktop = Path(path) if path else None
        if desktop is not None and (not desktop.is_dir() or desktop.resolve() == Path.home().resolve()):
            desktop = None
        return cls(data / "devshot", data / "applications", config / "autostart", desktop)

    @classmethod
    def current(cls) -> "LinuxInstallation | None":
        if not sys.platform.startswith("linux") or not getattr(sys, "frozen", False):
            return None
        install = cls.for_user()
        if install._owns_folder() and install.executable.resolve() == Path(sys.executable).resolve():
            return install
        return None

    @property
    def executable(self) -> Path:
        return self.folder / "Devshot"

    @property
    def capture_command(self) -> str:
        return shlex.join((str(self.executable), "--capture"))

    def _owns_folder(self) -> bool:
        try:
            first, *_ = (self.folder / _MARKER).read_text(encoding="utf-8").splitlines()
            return not self.folder.is_symlink() and first == _INSTALL_ID
        except (OSError, ValueError):
            return False

    def _entry(self, *, startup: bool = False) -> str:
        exe = _exec_path(self.executable)
        icon = _escape(str(self.folder / "devshot.png"))
        command = exe + " --background" if startup else exe
        entry = (
            f"[Desktop Entry]\nType=Application\nName=Devshot\nExec={command}\n"
            f"Icon={icon}\nTerminal=false\nCategories=Utility;\n{_ENTRY_OWNER}\n"
        )
        if not startup:
            entry += f"Actions=Capture;\n\n[Desktop Action Capture]\nName=Take Screenshot\nExec={exe} --capture\n"
        return entry

    @staticmethod
    def _read_entry(path: Path) -> list[str]:
        if path.is_symlink():
            return []
        try:
            return path.read_text(encoding="utf-8").splitlines()
        except (FileNotFoundError, UnicodeError):
            return []

    @staticmethod
    def _write_entry(path: Path, entry: str, mode: int = 0o644) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if (path.exists() or path.is_symlink()) and _ENTRY_OWNER not in LinuxInstallation._read_entry(path):
            raise OSError(f"The existing shortcut is not managed by Devshot: {path}")
        file = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
        temporary = Path(file.name)
        try:
            with file:
                file.write(entry)
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _remove_entry(path: Path) -> None:
        if _ENTRY_OWNER in LinuxInstallation._read_entry(path):
            path.unlink(missing_ok=True)

    def install(self, bundle: Path) -> None:
        """Install the bundle, replacing an older or same-version Devshot in place."""
        launch_entry = self._entry()
        menu = self.applications / _ENTRY_NAME
        existing = self.folder.exists() or self.folder.is_symlink()
        if existing and not self._owns_folder():
            raise OSError(f"Devshot cannot install over an existing folder: {self.folder}")
        if not (bundle / "Devshot").is_file() or not (bundle / "_internal").is_dir():
            raise OSError("The downloaded Devshot bundle is incomplete.")
        self.folder.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".devshot-install-", dir=self.folder.parent))
        staging = temporary / "payload"
        previous = temporary / "previous"
        installed = False
        keep_backup = False
        try:
            shutil.copytree(bundle, staging, symlinks=True)
            (staging / _MARKER).write_text(f"{_INSTALL_ID}\n{__version__}\n", encoding="utf-8")
            if existing:
                self.folder.rename(previous)
            try:
                staging.rename(self.folder)
                installed = True
                self._write_entry(menu, launch_entry)
            except OSError:
                try:
                    if installed:
                        self.folder.rename(staging)
                    if existing:
                        previous.rename(self.folder)
                except OSError as exc:
                    keep_backup = True
                    raise OSError(f"Could not roll back the installation. Recovery files remain in {temporary}.") from exc
                raise
        finally:
            # Retain the previous version until both the payload and menu entry
            # have been installed. If rollback itself fails, preserve the backup.
            if not keep_backup:
                shutil.rmtree(temporary, ignore_errors=True)
        if self.desktop is not None:
            try:
                self._write_entry(self.desktop / _ENTRY_NAME, launch_entry, 0o755)
            except OSError:
                # The app menu is always installed. Desktop shortcuts are optional.
                pass

    def open_app(self) -> None:
        env = os.environ.copy()
        original_library_path = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original_library_path is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original_library_path
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen([str(self.executable)], env=env, cwd=Path.home(), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def starts_at_login(self) -> bool:
        lines = self._read_entry(self.autostart / _ENTRY_NAME)
        return (_ENTRY_OWNER in lines and "Hidden=true" not in lines
                and "X-GNOME-Autostart-enabled=false" not in lines)

    def set_start_at_login(self, enabled: bool) -> None:
        destination = self.autostart / _ENTRY_NAME
        if enabled:
            self._write_entry(destination, self._entry(startup=True))
        else:
            self._remove_entry(destination)

    def uninstall(self) -> None:
        if not self._owns_folder():
            raise OSError("Devshot could not verify the installation folder.")
        self._remove_entry(self.autostart / _ENTRY_NAME)
        self._remove_entry(self.applications / _ENTRY_NAME)
        if self.desktop is not None:
            self._remove_entry(self.desktop / _ENTRY_NAME)
        shutil.rmtree(self.folder)
