"""Exercise real X11 capture and cross-process image clipboard under Xvfb."""

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from devshot.core.screenshot import ScreenshotEngine


class CaptureFixture(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#c0392b"))
        painter.end()


def main() -> None:
    app = QApplication([])
    window = CaptureFixture()
    # Xvfb has no window manager to honor a fullscreen-state request.
    window.setGeometry(app.primaryScreen().geometry())
    window.show()
    app.processEvents()
    QTest.qWait(200)
    pixmap = ScreenshotEngine.grab_fullscreen()
    pixel = pixmap.toImage().pixelColor(pixmap.width() // 2, pixmap.height() // 2)
    assert pixel.name() == "#c0392b", f"Wrong captured content: {pixel.name()}"
    app.clipboard().setPixmap(pixmap)
    child = subprocess.Popen(["xclip", "-selection", "clipboard", "-t", "image/png", "-o"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Drain the pipe while serving the X11 clipboard request.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(child.communicate, timeout=8)
        deadline = time.monotonic() + 10
        while not result.done() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        raw, error = result.result(timeout=1)
    assert child.returncode == 0, error.decode(errors="replace")
    transferred = QImage.fromData(raw, "PNG")
    assert not transferred.isNull(), "X11 clipboard did not deliver PNG data"
    assert transferred.pixelColor(transferred.width() // 2, transferred.height() // 2) == pixel
    window.close()
    print("X11 screen capture and cross-process PNG clipboard passed")


if __name__ == "__main__":
    main()
