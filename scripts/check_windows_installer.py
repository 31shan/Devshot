"""Exercise the MSI on a clean Windows test runner."""

import os
import subprocess
import sys
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from devshot import __version__
from devshot.utils.windows_install import INSTALL_KEY, STARTUP_TEMPLATE, WindowsInstallation


def _registration() -> tuple[Path, str] | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY) as key:
            return Path(winreg.QueryValueEx(key, "Executable")[0]), winreg.QueryValueEx(key, "ProductCode")[0]
    except FileNotFoundError:
        return None


def main() -> None:
    folder = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Devshot"
    startup = WindowsInstallation._startup_path()
    if folder.exists() or startup.exists() or _registration() is not None:
        raise RuntimeError("The installer check requires a Windows account without Devshot installed.")
    installer = ROOT / "release" / f"Devshot-{__version__}-windows-x64-Setup.msi"
    logs = ROOT / "build"
    settings = ["/qn", "/norestart", "/l*v"]
    exe = folder / "Devshot.exe"
    product = None
    try:
        subprocess.run(["msiexec.exe", "/i", str(installer), *settings, str(logs / "msi-test-install.log")],
                       check=True, timeout=120)
        registered = _registration()
        if registered is None:
            raise RuntimeError("Devshot's installation registration is missing.")
        installed, product = registered
        assert installed == exe and exe.is_file()
        assert (folder / STARTUP_TEMPLATE).is_file()
        subprocess.run([str(exe), "--self-test"], check=True, timeout=60)
        manager = WindowsInstallation(folder, product)
        assert not manager.starts_at_login()
        manager.set_start_at_login(True)
        assert manager.starts_at_login()
        manager.set_start_at_login(False)
        assert not manager.starts_at_login()
        manager.set_start_at_login(True)
    finally:
        if product is None and (registered := _registration()) is not None:
            _, product = registered
        if product is not None:
            subprocess.run(["msiexec.exe", "/x", product, *settings, str(logs / "msi-test-uninstall.log")],
                           check=True, timeout=120)
    assert not folder.exists() and not startup.exists() and _registration() is None
    print("Per-user setup, packaged rendering, and startup/uninstall cleanup passed.")


if __name__ == "__main__":
    main()
