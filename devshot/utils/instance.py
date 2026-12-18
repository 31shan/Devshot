"""Single-instance command delivery for desktop shortcuts on both platforms."""

import hashlib
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class AppInstance(QObject):
    command_received = Signal(str)

    def __init__(self, parent: QObject | None = None, name: str | None = None,
                 folder: Path | None = None) -> None:
        super().__init__(parent)
        identity = hashlib.sha256(str(Path.home()).encode()).hexdigest()[:16]
        self._name = name or "devshot_" + identity
        folder = folder if folder is not None else Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
        folder.mkdir(parents=True, exist_ok=True)
        self._lock = QLockFile(str(folder / (self._name + ".lock")))
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)

    def start_or_forward(self, command: str) -> bool:
        """Return True for the owner; otherwise deliver a command and return False."""
        if not self._lock.tryLock(0):
            self._forward(command)
            return False
        # Only the lock owner may clear a stale socket left after a crash.
        QLocalServer.removeServer(self._name)
        if not self._server.listen(self._name):
            self._lock.unlock()
            raise RuntimeError(self._server.errorString())
        return True

    def _forward(self, command: str) -> None:
        socket = QLocalSocket()
        deadline = monotonic() + 1.0
        while True:
            socket.connectToServer(self._name)
            if socket.waitForConnected(50):
                break
            # A new owner can hold the lock before it starts listening.
            if monotonic() >= deadline:
                raise RuntimeError("Devshot is starting or not responding. Try again shortly.")
            socket.abort()
            sleep(0.025)
        data = (command + "\n").encode()
        if socket.write(data) != len(data) or (socket.bytesToWrite() and not socket.waitForBytesWritten(3000)):
            raise RuntimeError("Could not send the command to Devshot.")
        socket.disconnectFromServer()

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.disconnected.connect(socket.deleteLater)
            socket.readyRead.connect(lambda s=socket: self._read(s))
            timer = QTimer(socket)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda s=socket: s.disconnectFromServer())
            timer.start(3000)
            if socket.bytesAvailable():
                self._read(socket)

    def _read(self, socket: QLocalSocket) -> None:
        if socket.bytesAvailable() > 32:
            socket.disconnectFromServer()
            return
        if socket.canReadLine():
            command = bytes(socket.readLine()).decode("utf-8", errors="replace").strip()
            if command in ("background", "capture", "quit", "show"):
                self.command_received.emit(command)
            socket.disconnectFromServer()

    def wait_until_free(self, timeout: float) -> bool:
        """Wait for another instance to release the lock, without taking it."""
        deadline = monotonic() + timeout
        while True:
            if self._lock.tryLock(0):
                self._lock.unlock()
                return True
            if monotonic() >= deadline:
                return False
            sleep(0.1)

    def close(self) -> None:
        self._server.close()
        self._lock.unlock()
