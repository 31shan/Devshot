"""Blur tile generation in physical pixels; cached by annotation objects."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPixmap


def _pixelate_fallback(pixmap: QPixmap, rect: QRect, block: int = 12) -> QPixmap:
    cropped = pixmap.copy(rect)
    if cropped.isNull():
        return QPixmap()
    tiny = cropped.scaled(max(1, rect.width() // block), max(1, rect.height() // block),
                          Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.FastTransformation)
    result = tiny.scaled(rect.width(), rect.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.FastTransformation)
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    return result


def _pillow_blur(pixmap: QPixmap, phys_rect: QRect, radius: int = 14) -> QPixmap:
    if phys_rect.width() < 1 or phys_rect.height() < 1:
        return QPixmap()
    try:
        from PIL import Image, ImageFilter

        cropped = pixmap.copy(phys_rect).toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = cropped.width(), cropped.height()
        pil = Image.frombytes("RGBA", (width, height), bytes(cropped.bits()))
        raw = pil.filter(ImageFilter.GaussianBlur(radius=radius)).tobytes("raw", "RGBA")
        result = QPixmap.fromImage(QImage(raw, width, height, QImage.Format.Format_RGBA8888))
        result.setDevicePixelRatio(pixmap.devicePixelRatio())
        return result
    except Exception:
        return _pixelate_fallback(pixmap, phys_rect)
