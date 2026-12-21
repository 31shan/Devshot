"""Exercise the packaged Linux setup using an isolated desktop home."""

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from devshot import __version__
from devshot.utils.linux_install import LinuxInstallation


def _wait_for_app(name: str, running: bool) -> None:
    from PySide6.QtNetwork import QLocalSocket

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        socket = QLocalSocket()
        socket.connectToServer(name)
        connected = socket.waitForConnected(100)
        socket.abort()
        if connected == running:
            return
        time.sleep(0.05)
    raise RuntimeError(f"Devshot did not {'start' if running else 'quit'}.")


def _check_umask(executable: Path) -> None:
    """The app started by setup must not inherit setup's private umask."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        for status in Path("/proc").glob("[0-9]*/status"):
            try:
                if Path(status.parent / "exe").resolve() != executable.resolve():
                    continue
                umask = next(line.split()[1] for line in status.read_text().splitlines()
                             if line.startswith("Umask:"))
            except (OSError, StopIteration):
                continue
            assert umask != "0077", "Devshot inherited setup's umask 077"
            return
        time.sleep(0.1)
    raise RuntimeError("Could not find the running Devshot process.")


def main() -> None:
    from PySide6.QtCore import QCoreApplication

    program = f"Devshot-{__version__}-linux-{platform.machine().lower()}-Setup.run"
    setup = ROOT / "release" / program
    with tempfile.TemporaryDirectory(prefix="devshot-linux-check-") as temporary:
        home = Path(temporary) / "Desktop user"
        data = home / "local data"
        config = home / "config"
        runtime = home / "runtime"
        runtime.mkdir(parents=True, mode=0o700)
        (home / "Desktop").mkdir()
        config.mkdir()
        (config / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Desktop"\n', encoding="utf-8")
        os.environ.update(HOME=str(home), XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(config),
                          XDG_CACHE_HOME=str(home / "cache"), XDG_RUNTIME_DIR=str(runtime),
                          QT_QPA_PLATFORM="offscreen")
        app = QCoreApplication([])
        name = "devshot_" + hashlib.sha256(str(home).encode()).hexdigest()[:16]
        manager = LinuxInstallation.for_user()
        try:
            subprocess.run(["sh", str(setup)], check=True, timeout=60)
            _wait_for_app(name, running=True)
            assert (manager.applications / "devshot.desktop").is_file()
            assert (home / "Desktop/devshot.desktop").is_file()
            assert not manager.starts_at_login()
            subprocess.run([str(manager.executable), "--self-test"], check=True, timeout=60)
            subprocess.run(["desktop-file-validate", str(manager.applications / "devshot.desktop")],
                           check=True, timeout=20)
            manager.set_start_at_login(True)
            assert manager.starts_at_login()
            _check_umask(manager.executable)
            # Running setup again (an update) replaces the install while the app runs.
            before = manager.folder.stat().st_ino
            subprocess.run(["sh", str(setup)], check=True, timeout=60)
            _wait_for_app(name, running=True)
            assert manager.folder.stat().st_ino != before, "setup did not replace the installation"
            assert manager.starts_at_login()
            _check_umask(manager.executable)
        finally:
            if manager.executable.is_file():
                subprocess.run([str(manager.executable), "--quit"], check=True, timeout=15)
                _wait_for_app(name, running=False)
                manager.uninstall()
        assert not manager.folder.exists()
        assert not (manager.autostart / "devshot.desktop").exists()
        assert not (manager.applications / "devshot.desktop").exists()
        assert not (home / "Desktop/devshot.desktop").exists()
    print("Linux setup, packaged launch, shortcut, opt-in startup and uninstall passed.")


if __name__ == "__main__":
    main()
