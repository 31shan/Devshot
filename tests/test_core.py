import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support import image
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QPixmap

from devshot.core.export import save_png
from devshot.core.history import AnnotationHistory
from devshot.core.objects import ArrowObject, FreehandObject, LineObject, RectObject
from devshot.core.screenshot import ScreenshotEngine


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
