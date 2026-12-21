"""Atomic, full-resolution PNG export shared by editor actions."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QSettings, QStandardPaths
from PySide6.QtGui import QPixmap

_FOLDER_KEY = "save_folder"


def _settings() -> QSettings:
    return QSettings("Devshot", "Devshot")


def default_folder() -> Path:
    """~/Pictures/Devshot on Linux, %USERPROFILE%\\Pictures\\Devshot on Windows."""
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return Path(pictures or Path.home()) / "Devshot"


def screenshots_folder() -> Path:
    """The folder chosen with "Change…", or the default under Pictures."""
    chosen = _settings().value(_FOLDER_KEY, "", str)
    return Path(chosen) if chosen and Path(chosen).is_absolute() else default_folder()


def set_screenshots_folder(folder: Path | None) -> None:
    settings = _settings()
    if folder is None or folder == default_folder():
        settings.remove(_FOLDER_KEY)
    else:
        settings.setValue(_FOLDER_KEY, str(folder))
    settings.sync()


def display_path(path: Path) -> str:
    """Show paths under the home folder as ~/…"""
    try:
        return str(Path("~") / path.relative_to(Path.home()))
    except ValueError:
        return str(path)


def save_png(pixmap: QPixmap, folder: Path | None = None) -> Path:
    """Write a unique PNG or raise OSError without reporting false success."""
    if pixmap.isNull():
        raise OSError("There is no image to save.")
    folder = folder if folder is not None else screenshots_folder()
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
