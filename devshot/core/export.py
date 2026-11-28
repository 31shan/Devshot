"""Atomic, full-resolution PNG export shared by editor actions."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtGui import QPixmap


def save_png(pixmap: QPixmap, folder: Path | None = None) -> Path:
    """Write a unique PNG or raise OSError without reporting false success."""
    if pixmap.isNull():
        raise OSError("There is no image to save.")
    folder = folder if folder is not None else Path.home() / "devshots"
    folder.mkdir(parents=True, exist_ok=True)
    stem = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    path = folder / f"{stem}.png"
    suffix = 1
    while path.exists():
        path = folder / f"{stem}_{suffix}.png"
        suffix += 1
    output = QSaveFile(str(path))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(output.errorString())
    if not pixmap.save(output, "PNG"):
        output.cancelWriting()
        raise OSError(f"Could not encode PNG: {path}")
    if not output.commit():
        raise OSError(f"Could not save {path}: {output.errorString()}")
    return path
