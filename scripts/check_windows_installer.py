"""Exercise the MSI on a clean Windows test runner."""

import os
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from devshot import __version__
from devshot.utils.windows_install import INSTALL_KEY, STARTUP_TEMPLATE, WindowsInstallation
from scripts import build_windows_installer


def _registration() -> tuple[Path, str] | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY) as key:
            return Path(winreg.QueryValueEx(key, "Executable")[0]), winreg.QueryValueEx(key, "ProductCode")[0]
    except FileNotFoundError:
        return None


def _check_upgrade(installer: Path, logs: Path, folder: Path, startup: Path) -> None:
    # Generate an older MSI using the same payload and UpgradeCode so the
    # real Windows Installer upgrade path is exercised without downloading a release.
    with tempfile.TemporaryDirectory(prefix="msi-upgrade-test-", dir=logs) as temporary:
        with patch.object(build_windows_installer, "__version__", "0.0.1"):
            previous = build_windows_installer.build_installer(
                ROOT / "dist" / "Devshot", Path(temporary), logs / "Devshot.ico"
            )
        for enabled in (False, True):
            case = "enabled" if enabled else "disabled"
            settings = ["/qn", "/norestart", "/l*v"]
            try:
                subprocess.run(["msiexec.exe", "/i", str(previous), *settings,
                                str(logs / f"msi-test-previous-{case}.log")], check=True, timeout=120)
                registered = _registration()
                assert registered is not None
                exe, old_product = registered
                assert exe == folder / "Devshot.exe"
                manager = WindowsInstallation(folder, old_product)
                manager.set_start_at_login(enabled)
                assert manager.starts_at_login() == enabled

                subprocess.run(["msiexec.exe", "/i", str(installer), *settings,
                                str(logs / f"msi-test-upgrade-{case}.log")], check=True, timeout=120)
                registered = _registration()
                assert registered is not None
                exe, new_product = registered
                assert exe == folder / "Devshot.exe" and exe.is_file()
                assert new_product != old_product
                assert WindowsInstallation(folder, new_product).starts_at_login() == enabled
            finally:
                registered = _registration()
                if registered is not None:
                    subprocess.run(["msiexec.exe", "/x", registered[1], *settings,
                                    str(logs / f"msi-test-upgrade-uninstall-{case}.log")],
                                   check=True, timeout=120)
            assert not folder.exists() and not startup.exists() and _registration() is None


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
    _check_upgrade(installer, logs, folder, startup)
    print("Per-user setup, packaged rendering, startup preservation during upgrades, and uninstall cleanup passed.")


if __name__ == "__main__":
    main()
