"""Freeze desktop screens and compose selections at native resolution."""

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QImage, QPainter, QPixmap, QScreen


def physical_rect(rect: QRect, dpr: float) -> QRect:
    """Include every physical pixel touched by a screen-local logical rectangle."""
    if rect.isEmpty():
        return QRect()
    return QRectF(
        rect.x() * dpr, rect.y() * dpr, rect.width() * dpr, rect.height() * dpr
    ).toAlignedRect()


def _grab_with_mss(screen: QScreen) -> QPixmap:
    """Fall back to MSS only when it can identify the selected screen."""
    import mss

    geometry = screen.geometry()
    dpr = screen.devicePixelRatio()
    native_size = physical_rect(QRect(0, 0, geometry.width(), geometry.height()), dpr).size()
    with mss.mss() as capture:
        candidates = [
            monitor for monitor in capture.monitors[1:]
            if abs(monitor["width"] - native_size.width()) <= 1
            and abs(monitor["height"] - native_size.height()) <= 1
        ]
        positioned = [
            monitor for monitor in candidates
            if (monitor["left"], monitor["top"]) == (geometry.x(), geometry.y())
        ]
        matching = positioned or candidates
        if len(matching) != 1:
            raise RuntimeError("Could not identify the selected monitor.")
        shot = capture.grab(matching[0])

    # MSS delivers BGRx. Discard the undefined alpha byte.
    image = QImage(shot.raw, shot.width, shot.height, QImage.Format.Format_ARGB32)
    pixmap = QPixmap.fromImage(image.convertToFormat(QImage.Format.Format_RGB32))
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


@dataclass(frozen=True)
class ScreenFrame:
    screen: QScreen
    geometry: QRect
    pixmap: QPixmap

    @property
    def native_rect(self) -> QRect:
        # On Windows and X11 Qt scales the screen size around its native origin.
        return QRect(self.geometry.topLeft(), self.pixmap.size())

    def native_point(self, position: QPoint | QPointF) -> QPoint:
        return self.native_rect.topLeft() + QPoint(
            round(position.x() * self.pixmap.width() / self.geometry.width()),
            round(position.y() * self.pixmap.height() / self.geometry.height()),
        )

    def overlay_rect(self, native: QRect) -> QRectF:
        local = native.translated(-self.native_rect.topLeft())
        sx = self.geometry.width() / self.pixmap.width()
        sy = self.geometry.height() / self.pixmap.height()
        return QRectF(local.x() * sx, local.y() * sy, local.width() * sx, local.height() * sy)


class DesktopSnapshot:
    """Screen frames share native desktop coordinates. The first is the start screen."""

    def __init__(self, frames: tuple[ScreenFrame, ...]) -> None:
        self.frames = frames
        self.bounds = QRect()
        for frame in frames:
            self.bounds = self.bounds.united(frame.native_rect)

    def crop(self, region: QRect) -> tuple[QPixmap, QScreen]:
        parts = [(frame, frame.native_rect.intersected(region)) for frame in self.frames]
        parts = [(frame, rect) for frame, rect in parts if not rect.isEmpty()]
        if not parts:
            raise ValueError("The capture region is outside the desktop.")

        # Prefer the start screen for spanning captures. If the selection was
        # moved away from it, use the screen covering most of the crop.
        reference = parts[0][0]
        if reference is not self.frames[0]:
            reference = max(parts, key=lambda part: part[1].width() * part[1].height())[0]
        for frame, overlap in parts:
            if overlap == region:
                return frame.pixmap.copy(region.translated(-frame.native_rect.topLeft())), frame.screen

        result = QPixmap(region.size())
        result.fill(Qt.GlobalColor.transparent)
        with QPainter(result) as painter:
            for frame, overlap in reversed(parts):
                painter.drawPixmap(
                    overlap.translated(-region.topLeft()),
                    frame.pixmap,
                    overlap.translated(-frame.native_rect.topLeft()),
                )
        result.setDevicePixelRatio(reference.pixmap.devicePixelRatio())
        return result, reference.screen


class ScreenshotEngine:
    """Freeze screens before showing the selection overlay."""

    @staticmethod
    def target_screen() -> QScreen | None:
        return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()

    @staticmethod
    def grab_desktop(start: QScreen | None = None) -> DesktopSnapshot:
        start = start or ScreenshotEngine.target_screen()
        if start is None:
            raise RuntimeError("No desktop screen is available.")
        screens = [start, *(screen for screen in start.virtualSiblings() if screen != start)]
        return DesktopSnapshot(tuple(
            ScreenFrame(screen, screen.geometry(), ScreenshotEngine.grab_fullscreen(screen))
            for screen in screens
        ))

    @staticmethod
    def grab_fullscreen(screen: QScreen | None = None) -> QPixmap:
        screen = screen or ScreenshotEngine.target_screen()
        if screen is None:
            raise RuntimeError("No desktop screen is available.")

        # Qt's native Windows and X11 backends resolve the selected screen's
        # origin and return native pixels with the screen's device pixel ratio.
        pixmap = screen.grabWindow(0)
        if not pixmap.isNull():
            return pixmap
        try:
            pixmap = _grab_with_mss(screen)
        except Exception as exc:
            raise RuntimeError(f"Could not capture the selected screen: {exc}") from exc
        if pixmap.isNull():
            raise RuntimeError("Screen capture was denied or is unavailable in this session.")
        return pixmap

    @staticmethod
    def crop_region(pixmap: QPixmap, rect: QRect) -> QPixmap:
        """Translate a logical overlay rectangle to native screenshot pixels."""
        dpr = pixmap.devicePixelRatio()
        bounds = QRect(0, 0, pixmap.width(), pixmap.height())
        region = physical_rect(rect, dpr).intersected(bounds)
        if region.isEmpty():
            raise ValueError("The capture region is outside the screen.")
        cropped = pixmap.copy(region)
        cropped.setDevicePixelRatio(dpr)
        return cropped
