import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.support import image
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPixmap

from devshot.core import export
from devshot.core.export import save_png
from devshot.core.history import AnnotationHistory
from devshot.core.blur import _pillow_blur
from devshot.core.objects import ArrowObject, BlurObject, FreehandObject, LineObject, RectObject, TextObject
from devshot.core.screenshot import DesktopSnapshot, ScreenFrame, ScreenshotEngine


class GeometryTests(unittest.TestCase):
    def test_endpoint_resize_uses_drag_origin_in_both_directions(self):
        for cls in (LineObject, ArrowObject):
            for start, end in ((QPoint(0, 0), QPoint(100, 100)),
                               (QPoint(100, 100), QPoint(0, 0))):
                with self.subTest(cls=cls.__name__, start=start):
                    obj = cls(start, end)
                    obj.begin_resize()
                    origin = obj.bounding_rect()
                    obj._resize_from_handles("br", origin, QPoint(10, 0))
                    obj._resize_from_handles("br", origin, QPoint(20, 0))
                    self.assertEqual(obj._end, end + QPoint(20, 0))
                    obj.begin_resize()
                    obj._resize_from_handles("br", obj.bounding_rect(), QPoint(-5, 0))
                    self.assertEqual(obj._end, end + QPoint(15, 0))

    def test_crop_maps_logical_to_physical_at_fractional_dpi(self):
        result = ScreenshotEngine.crop_region(image(dpr=1.5), QRect(10, 20, 40, 30))
        self.assertEqual((result.width(), result.height()), (60, 45))
        self.assertEqual(result.devicePixelRatio(), 1.5)

    def test_crop_rejects_empty_region(self):
        with self.assertRaises(ValueError):
            ScreenshotEngine.crop_region(image(), QRect(500, 500, 10, 10))

    def test_crop_includes_fractional_right_and_bottom_edges(self):
        result = ScreenshotEngine.crop_region(image(dpr=1.25), QRect(3, 3, 2, 2))
        self.assertEqual((result.width(), result.height()), (4, 4))

    def test_grab_uses_the_screen_under_the_pointer(self):
        secondary = Mock()
        primary = Mock()
        native = image(dpr=1.25)
        secondary.grabWindow.return_value = native
        with patch("devshot.core.screenshot.QGuiApplication.screenAt", return_value=secondary), \
             patch("devshot.core.screenshot.QGuiApplication.primaryScreen", return_value=primary):
            self.assertIs(ScreenshotEngine.grab_fullscreen(), native)
        secondary.grabWindow.assert_called_once_with(0)
        primary.grabWindow.assert_not_called()

    def test_desktop_crop_stitches_mixed_dpi_frames_with_native_pixels(self):
        primary = ScreenFrame(Mock(), QRect(0, 0, 200, 160), image())
        secondary = ScreenFrame(Mock(), QRect(-200, 20, 160, 128), image("red", dpr=1.25))
        desktop = DesktopSnapshot((primary, secondary))
        crop, screen = desktop.crop(QRect(-10, 10, 20, 30))
        self.assertIs(screen, primary.screen)
        self.assertEqual((crop.width(), crop.height()), (20, 30))
        pixels = crop.toImage()
        self.assertEqual(pixels.pixelColor(0, 9).alpha(), 0)
        self.assertEqual(pixels.pixelColor(9, 10), QColor("red"))
        self.assertEqual(pixels.pixelColor(10, 10), QColor("white"))
        crop, screen = desktop.crop(QRect(-10, 20, 10, 20))
        self.assertIs(screen, secondary.screen)
        self.assertEqual(crop.devicePixelRatio(), 1.25)

    def test_text_box_fits_long_and_wide_glyphs(self):
        obj = TextObject(QPoint(5, 5), "WWWWWWWW " * 6)
        width = QFontMetrics(obj._font).horizontalAdvance(obj.text)
        self.assertGreater(width, 600)
        self.assertGreaterEqual(obj.bounding_rect().width(), width)

    def test_blur_that_crosses_an_edge_does_not_stretch_the_tile(self):
        source_image = QImage(100, 40, QImage.Format.Format_RGB32)
        for x in range(source_image.width()):
            for y in range(source_image.height()):
                source_image.setPixelColor(x, y, QColor(2 * x, 2 * x, 2 * x))
        source = QPixmap.fromImage(source_image)
        blur = BlurObject(source, QPoint(70, 5), QPoint(115, 34))
        actual = source.copy()
        with QPainter(actual) as painter:
            blur.paint(painter)
        expected = _pillow_blur(source, QRect(70, 5, 30, 30), radius=blur.BLUR_RADIUS).toImage()
        self.assertEqual(actual.copy(QRect(70, 5, 30, 30)).toImage(), expected)


class HistoryTests(unittest.TestCase):
    def test_create_move_delete_and_redo_branch(self):
        history = AnnotationHistory()
        obj = RectObject(QPoint(0, 0), QPoint(20, 20))
        history.record([obj])
        obj.move_by(10, 0)
        history.record([obj])
        history.record([])
        self.assertEqual(history.undo()[0]._start, QPoint(10, 0))
        self.assertEqual(history.undo()[0]._start, QPoint(0, 0))
        self.assertEqual(history.redo()[0]._start, QPoint(10, 0))
        history.record([])
        self.assertIsNone(history.redo())

    def test_freehand_snapshots_do_not_share_mutable_points(self):
        obj = FreehandObject(QPoint(0, 0))
        obj.add_point(QPoint(20, 20))
        history = AnnotationHistory()
        history.record([obj])
        obj.move_by(10, 10)
        history.record([obj])
        restored = history.undo()[0]
        self.assertEqual(restored._pts[0].toPoint(), QPoint(0, 0))
        restored.move_by(50, 50)
        history.redo()
        self.assertEqual(history.undo()[0]._pts[0].toPoint(), QPoint(0, 0))

    def test_history_is_bounded(self):
        history = AnnotationHistory(limit=2)
        obj = RectObject(QPoint(), QPoint(20, 20))
        for _ in range(4):
            obj.move_by(1, 0)
            history.record([obj])
        self.assertEqual(history.undo()[0]._start.x(), 3)
        self.assertEqual(history.undo()[0]._start.x(), 2)
        self.assertIsNone(history.undo())


class SaveFolderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        from PySide6.QtCore import QSettings
        settings = QSettings(str(self.root / "settings.ini"), QSettings.Format.IniFormat)
        patcher = patch("devshot.core.export._settings", return_value=settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_to_devshot_folder_under_pictures(self):
        with patch("devshot.core.export.QStandardPaths.writableLocation", return_value=str(self.root / "Pictures")):
            self.assertEqual(export.screenshots_folder(), self.root / "Pictures" / "Devshot")
            saved = save_png(image())
        self.assertEqual(saved.parent, self.root / "Pictures" / "Devshot")

    def test_chosen_folder_is_used_and_can_be_reset(self):
        chosen = self.root / "elsewhere"
        export.set_screenshots_folder(chosen)
        self.assertEqual(export.screenshots_folder(), chosen)
        export.set_screenshots_folder(None)
        self.assertEqual(export.screenshots_folder(), export.default_folder())

    def test_home_paths_are_shortened(self):
        self.assertEqual(export.display_path(Path.home() / "Pictures" / "a.png"),
                         str(Path("~") / "Pictures" / "a.png"))


class ExportTests(unittest.TestCase):
    def test_png_is_full_resolution_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("devshot.core.export.datetime") as clock:
                clock.now.return_value.strftime.return_value = "same_timestamp"
                first = save_png(image(dpr=2), Path(folder))
                second = save_png(image("red"), Path(folder))
            self.assertNotEqual(first, second)
            saved = QPixmap(str(first))
            self.assertEqual((saved.width(), saved.height()), (200, 160))
            self.assertEqual(saved.toImage().pixelColor(0, 0).name(), "#ffffff")

    def test_null_image_fails(self):
        with self.assertRaises(OSError):
            save_png(QPixmap())

    def test_encoding_failure_is_reported_and_atomic_write_cancelled(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("devshot.core.export.QSaveFile") as output:
                output.return_value.open.return_value = True
                with patch.object(QPixmap, "save", return_value=False):
                    with self.assertRaises(OSError):
                        save_png(image(), Path(folder))
                output.return_value.cancelWriting.assert_called_once()
                output.return_value.commit.assert_not_called()
