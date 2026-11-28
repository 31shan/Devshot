"""Screenshot capture engine — cross-platform (Windows + Linux).

HiDPI / Quality note
--------------------
`QScreen.grabWindow(0)` and `PIL.ImageGrab.grab()` both suffer from DPI
awareness issues on Windows: the Python process may have a different DPI
awareness level than Qt, causing the capture to happen at a scaled-down
virtual resolution (e.g. 1480×1055 instead of the true 1920×1080).

We use the `mss` library as the primary capture method.  `mss` explicitly
sets DPI awareness to PER_MONITOR_AWARE before calling the Win32 GDI APIs,
guaranteeing that the returned buffer is always in native physical pixels.
Falls back to `QScreen.grabWindow(0)` on platforms without `mss`.

Coordinate contract
-------------------
- `grab_fullscreen()` → QPixmap whose size in *physical* pixels matches the
  true native resolution; devicePixelRatio is stamped so Qt maps logical↔phys.
- `crop_region(pixmap, rect)` → rect is in *logical* overlay coordinates;
  we multiply by DPR to address physical pixels before calling pixmap.copy().
"""

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication


def _grab_with_mss() -> QPixmap | None:
    """Capture the primary screen using `mss` at true native physical resolution.

    `mss` sets DPI awareness to PER_MONITOR_AWARE internally before issuing
    the Win32 BitBlt, so the result is always in native physical pixels
    regardless of how Python or Qt configured the process DPI awareness.

    Returns None if mss is not installed.
    """
    try:
        import mss

        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("No screen is available.")
        dpr = screen.devicePixelRatio()
        geometry = screen.geometry()
        with mss.mss() as sct:
            # MSS enumeration order need not match Qt's primary screen.
            candidates = [m for m in sct.monitors[1:] if
                          abs(m["width"] - geometry.width() * dpr) <= 1 and
                          abs(m["height"] - geometry.height() * dpr) <= 1]
            positioned = [m for m in candidates if
                          m["left"] == geometry.x() and m["top"] == geometry.y()]
            if len(positioned) == 1:
                monitor = positioned[0]
            elif len(candidates) == 1:
                monitor = candidates[0]
            else:
                return None  # Qt can identify the primary monitor unambiguously.
            shot = sct.grab(monitor)

        # MSS supplies BGRx. Convert to owned, opaque Qt pixels since the
        # fourth byte can contain an invalid alpha value.
        image = QImage(shot.raw, shot.width, shot.height, QImage.Format.Format_ARGB32)
        px = QPixmap.fromImage(image.convertToFormat(QImage.Format.Format_RGB32))

        # Stamp DPR so Qt maps physical→logical correctly for the overlay
        screen = QApplication.primaryScreen()
        px.setDevicePixelRatio(screen.devicePixelRatio())

        dpr = screen.devicePixelRatio()
        print(f"[screenshot] mss grab: {px.width()}x{px.height()} physical px "
              f"(DPR: {dpr:.2f}, logical equiv: "
              f"{int(px.width()/dpr)}x{int(px.height()/dpr)})")
        return px

    except ImportError:
        print("[screenshot] mss not installed — falling back to Qt grab.")
        return None
    except PermissionError as exc:
        print(f"[screenshot] mss BitBlt permission denied ({exc}) — falling back to Qt grab.")
        return None
    except Exception as exc:
        print(f"[screenshot] mss grab failed ({exc}) — falling back to Qt grab.")
        return None


class ScreenshotEngine:
    """Grabs screen content at true native physical resolution.

    IMPORTANT: always call grab_fullscreen() BEFORE showing any overlay,
    otherwise the overlay itself will appear in the captured image.
    """

    @staticmethod
    def grab_fullscreen() -> QPixmap:
        """Capture the entire primary screen at maximum quality.

        Tries mss first (guaranteed physical-pixel capture on all platforms).
        Falls back to Qt's QScreen.grabWindow() if mss is not available.
        """
        px = _grab_with_mss()
        if px is not None:
            return px

        # Qt fallback (when mss is not installed)
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("No desktop screen is available.")
        px = screen.grabWindow(0)
        if px.isNull():
            raise RuntimeError("Screen capture was denied or is unavailable in this session.")
        px.setDevicePixelRatio(screen.devicePixelRatio())
        dpr = screen.devicePixelRatio()
        print(f"[screenshot] Qt grab: {px.width()}x{px.height()} physical px (DPR: {dpr:.2f})")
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
        phys = phys.intersected(QRect(0, 0, pixmap.width(), pixmap.height()))
        if phys.isEmpty():
            raise ValueError("The capture region is outside the screen.")
        cropped = pixmap.copy(phys)
        cropped.setDevicePixelRatio(dpr)
        return cropped
