"""Management actions for Devshot's per-user Windows installation."""

import ctypes
import os
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

INSTALL_KEY = r"Software\Devshot"
STARTUP_LINK = "Devshot Background.lnk"
STARTUP_TEMPLATE = "Devshot Startup.lnk"


@dataclass(frozen=True)
class WindowsInstallation:
    folder: Path
    product_code: str

    @classmethod
    def current(cls) -> "WindowsInstallation | None":
        if sys.platform != "win32" or not getattr(sys, "frozen", False):
            return None
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY) as key:
                exe, _ = winreg.QueryValueEx(key, "Executable")
                product, _ = winreg.QueryValueEx(key, "ProductCode")
            if Path(sys.executable).resolve() != Path(exe).resolve():
                return None
            return cls(Path(exe).parent, "{" + str(uuid.UUID(product)).upper() + "}")
        except (OSError, ValueError, TypeError):
            return None

    @staticmethod
    def _startup_path() -> Path:
        # CSIDL_STARTUP resolves this user's Startup folder, including redirection.
        folder = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, folder) != 0:
            raise OSError("Windows could not locate your Startup folder.")
        return Path(folder.value) / STARTUP_LINK

    def starts_at_login(self) -> bool:
        return self._startup_path().is_file()

    def set_start_at_login(self, enabled: bool) -> None:
        link = self._startup_path()
        if enabled:
            shutil.copyfile(self.folder / STARTUP_TEMPLATE, link)
        else:
            link.unlink(missing_ok=True)

    def uninstall(self) -> None:
        executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "msiexec.exe"
        subprocess.Popen([str(executable), "/x", self.product_code, "/qb", "/norestart"], close_fds=True)
