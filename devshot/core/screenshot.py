"""Screenshot capture engine — cross-platform (Windows + Linux).

HiDPI note:
    On displays with devicePixelRatio > 1 (e.g. 150 % Windows scaling),
    `QScreen.grabWindow(0)` returns a pixmap whose physical pixel dimensions are
    (logical_size × DPR).  We must:
      1. Store that DPR on the pixmap so Qt's renderer knows how to scale it.
      2. Translate any logical-coordinate crop rect to physical-pixel coordinates
         before calling pixmap.copy(), then tag the result with the same DPR.
"""

from PySide6.QtCore import QRect
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication


class ScreenshotEngine:
    """Grabs screen content via Qt's QScreen API.

    IMPORTANT: always call grab_fullscreen() BEFORE showing any overlay,
    otherwise the overlay itself will appear in the captured image.
    """

    @staticmethod
    def grab_fullscreen() -> QPixmap:
        """Capture the entire primary screen.

        Explicitly stamps the pixmap with the screen's devicePixelRatio so that
        downstream code (overlay paint, crop) can work in physical pixel space.
        """
        screen = QApplication.primaryScreen()
        px = screen.grabWindow(0)
        # Qt 6 should set DPR automatically, but be explicit for safety.
        px.setDevicePixelRatio(screen.devicePixelRatio())
        return px

    @staticmethod
    def crop_region(pixmap: QPixmap, rect: QRect) -> QPixmap:
        """Return the cropped sub-image for a *logical* QRect.

        `rect` comes from the overlay widget which works in logical coordinates.
        The grabbed pixmap lives in physical pixels, so we scale the rect by DPR
        before cropping, then tag the result with the same DPR so preview widgets
        render it at the correct size.
        """
        dpr = pixmap.devicePixelRatio()
        phys = QRect(
            int(rect.x()      * dpr), int(rect.y()      * dpr),
            int(rect.width()  * dpr), int(rect.height() * dpr),
        )
        cropped = pixmap.copy(phys)
        cropped.setDevicePixelRatio(dpr)
        return cropped
