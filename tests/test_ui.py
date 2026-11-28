import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support import APP, dispose, image
from PySide6.QtCore import QPoint, QEvent, QRect, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest

from devshot.core.export import save_png
from devshot.core.objects import TextObject
from devshot.main import LauncherWindow
from devshot.ui.canvas import AnnotationCanvas
from devshot.ui.editor import EditorWindow
from devshot.ui.overlay import OverlayWindow


class CanvasTests(unittest.TestCase):
    def setUp(self):
        self.canvas = AnnotationCanvas(image())
        self.canvas.resize(600, 500)
        self.canvas.show()
        APP.processEvents()

    def tearDown(self):
        dispose(self.canvas)

    def test_text_commit_is_undoable_and_escape_does_not_need_extra_press(self):
        self.canvas._open_text_input(QPoint(200, 200), QPoint(20, 20))
        self.canvas._text_input.setText("hello")
        self.canvas._commit_text()
        self.assertEqual(len(self.canvas.objects()), 1)
        QTest.keyClick(self.canvas, Qt.Key.Key_Escape)
        self.assertIsNone(self.canvas._selected)
        self.canvas.undo()
        self.assertEqual(self.canvas.objects(), [])
        self.canvas.redo()
        self.assertEqual(self.canvas.objects()[0].text, "hello")

    def test_cancel_text_leaves_no_annotation(self):
        self.canvas._open_text_input(QPoint(200, 200), QPoint(20, 20))
        inp = self.canvas._text_input
        inp.setText("discard me")
        QTest.keyClick(inp, Qt.Key.Key_Escape)
        self.assertEqual(self.canvas.objects(), [])

    def test_existing_text_can_be_edited_and_undone(self):
        obj = TextObject(QPoint(20, 20), "old")
        self.canvas._objects.append(obj)
        self.canvas._history.record(self.canvas._objects)
        self.canvas._editing_object = obj
        self.canvas._open_text_input(QPoint(200, 200), QPoint(20, 20))
        self.assertEqual(self.canvas._text_input.text(), "old")
        self.canvas._text_input.setText("new")
        self.canvas._commit_text()
        self.assertEqual(len(self.canvas.objects()), 1)
        self.canvas.undo()
        self.assertEqual(self.canvas.objects()[0].text, "old")

    def test_drawing_and_moving_are_separate_undo_steps(self):
        start = self.canvas._to_widget(QPoint(20, 20))
        end = self.canvas._to_widget(QPoint(80, 60))
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=end)
        self.assertEqual(len(self.canvas.objects()), 1)
        original = self.canvas.objects()[0].bounding_rect()
        center = self.canvas._to_widget(original.center())
        moved = self.canvas._to_widget(original.center() + QPoint(10, 10))
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(self.canvas, moved)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=moved)
        self.assertNotEqual(self.canvas.objects()[0].bounding_rect(), original)
        self.canvas.undo()
        self.assertEqual(self.canvas.objects()[0].bounding_rect(), original)
        self.canvas.undo()
        self.assertEqual(self.canvas.objects(), [])
        self.canvas.redo()
        self.assertEqual(self.canvas.objects()[0].bounding_rect(), original)

    def test_delete_and_shape_resize_can_be_undone(self):
        from devshot.core.objects import RectObject
        obj = RectObject(QPoint(20, 20), QPoint(80, 60))
        self.canvas._objects.append(obj)
        self.canvas._history.record(self.canvas._objects)
        self.canvas._selected = obj
        from devshot.ui.canvas import _State
        self.canvas._state = _State.SELECTED
        original = obj.bounding_rect()
        handle = self.canvas._to_widget(obj.get_handles()["br"].center())
        end = handle + QPoint(30, 30)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=handle)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=end)
        self.assertGreater(obj.bounding_rect().width(), original.width())
        QTest.keyClick(self.canvas, Qt.Key.Key_Delete)
        self.assertEqual(self.canvas.objects(), [])
        self.canvas.undo()
        self.assertGreater(self.canvas.objects()[0].bounding_rect().width(), original.width())
        self.canvas.undo()
        self.assertEqual(self.canvas.objects()[0].bounding_rect(), original)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.editor = EditorWindow(image())
        self.editor._focus_timer.stop()

    def tearDown(self):
        dispose(self.editor)

    def test_save_failure_keeps_editor_open_and_shows_error(self):
        with patch.object(self.editor, "_save_to_file", side_effect=OSError("disk full")):
            self.editor._action_save_close()
        self.assertFalse(self.editor._closing)
        self.assertIn("disk full", self.editor._toast.text())

    def test_markdown_reflects_current_image_and_is_not_shared_between_editors(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("devshot.ui.editor.save_png", side_effect=lambda px: save_png(px, Path(folder))):
                self.editor._action_markdown_copy()
                first = self.editor._saved_path
                self.editor._action_markdown_copy()
                self.assertEqual(first, self.editor._saved_path)
                self.editor._canvas._objects.append(TextObject(QPoint(5, 5), "changed"))
                self.editor._action_markdown_copy()
                self.assertNotEqual(first, self.editor._saved_path)
                other = EditorWindow(image("red"))
                other._focus_timer.stop()
                try:
                    other._action_markdown_copy()
                    self.assertNotEqual(other._saved_path, self.editor._saved_path)
                    self.assertIn(other._saved_path.as_uri(), APP.clipboard().text())
                finally:
                    dispose(other)

    def test_inline_input_owns_clipboard_and_undo_shortcuts(self):
        self.editor._canvas._open_text_input(QPoint(200, 200), QPoint(20, 20))
        from PySide6.QtGui import QKeySequence, QShortcut
        shortcuts = self.editor.findChildren(QShortcut)
        self.assertTrue(all(not sc.isEnabled() for sc in shortcuts))
        self.editor._canvas._commit_text()
        self.assertTrue(all(sc.isEnabled() for sc in shortcuts))


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        with patch.object(LauncherWindow, "_setup_tray_and_hotkey"):
            self.launcher = LauncherWindow()

    def tearDown(self):
        if self.launcher._editor is not None:
            self.launcher._editor.close()
            APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        dispose(self.launcher)

    def test_repeated_capture_requests_are_coalesced(self):
        self.launcher._trigger()
        self.launcher._capture_timer.stop()
        self.assertTrue(self.launcher._capture_active)
        self.launcher._trigger()
        self.assertFalse(self.launcher._capture_timer.isActive())

    def test_editor_close_releases_session_and_restores_launcher(self):
        self.launcher._capture_active = True
        self.launcher._open_editor(image())
        self.launcher._editor._focus_timer.stop()
        self.launcher._editor.close()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertIsNone(self.launcher._editor)
        self.assertFalse(self.launcher._capture_active)
        self.assertTrue(self.launcher.isVisible())

    def test_capture_failure_recovers_controls(self):
        self.launcher._capture_active = True
        with patch("devshot.main.ScreenshotEngine.grab_fullscreen", side_effect=RuntimeError("denied")):
            self.launcher._grab_and_show()
        self.assertFalse(self.launcher._capture_active)
        self.assertTrue(self.launcher._shot_btn.isEnabled())
        self.assertIn("denied", self.launcher._status.text())


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.overlay = OverlayWindow(image())

    def tearDown(self):
        dispose(self.overlay)

    def test_auto_repeat_release_does_not_interrupt_held_arrow(self):
        self.overlay._held_keys.add(Qt.Key.Key_Right)
        event = QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Right,
                          Qt.KeyboardModifier.NoModifier, "", True)
        self.overlay.keyReleaseEvent(event)
        self.assertIn(Qt.Key.Key_Right, self.overlay._held_keys)

    def test_focus_loss_resets_keyboard_state(self):
        self.overlay._held_keys.add(Qt.Key.Key_Right)
        self.overlay._ctrl_held = True
        self.overlay._key_timer.start()
        self.overlay.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
        self.assertFalse(self.overlay._held_keys)
        self.assertFalse(self.overlay._ctrl_held)
        self.assertFalse(self.overlay._key_timer.isActive())
