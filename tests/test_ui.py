import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support import APP, dispose, image
from PySide6.QtCore import QPoint, QEvent, QRect, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from devshot.core.export import save_png
from devshot.core.objects import TextObject, ToolType
from devshot.core.screenshot import DesktopSnapshot, ScreenFrame
from devshot.main import LauncherWindow
from devshot.ui.canvas import AnnotationCanvas
from devshot.ui.editor import EditorWindow
from devshot.ui.overlay import DesktopOverlay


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
        QTest.keyClick(self.canvas, Qt.Key.Key_V)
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
        QTest.keyClick(self.canvas, Qt.Key.Key_V)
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

    def test_draw_over_an_existing_shape(self):
        for tool, start, end in (
            (ToolType.RECT, QPoint(20, 20), QPoint(90, 80)),
            (ToolType.CIRCLE, QPoint(35, 35), QPoint(65, 65)),
        ):
            self.canvas.set_tool(tool)
            QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=self.canvas._to_widget(start))
            QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=self.canvas._to_widget(end))
        self.assertEqual(len(self.canvas.objects()), 2)

    def drag(self, start, end):
        start, end = self.canvas._to_widget(start), self.canvas._to_widget(end)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=end)

    def test_new_line_can_be_moved_and_its_ends_dragged_without_select(self):
        for tool in (ToolType.LINE, ToolType.ARROW):
            with self.subTest(tool=tool):
                self.canvas.set_tool(tool)
                before = len(self.canvas.objects())
                self.drag(QPoint(20, 60), QPoint(120, 60))
                obj = self.canvas.objects()[-1]
                self.drag(QPoint(70, 60), QPoint(80, 75))
                self.assertEqual((obj._start, obj._end), (QPoint(30, 75), QPoint(130, 75)))
                self.drag(QPoint(30, 75), QPoint(30, 95))
                self.assertEqual((obj._start, obj._end), (QPoint(30, 95), QPoint(130, 75)))
                self.assertEqual(len(self.canvas.objects()), before + 1)

    def test_new_shape_moves_by_outline_but_inside_stays_drawable(self):
        self.drag(QPoint(20, 20), QPoint(140, 120))
        self.drag(QPoint(50, 20), QPoint(55, 25))
        self.assertEqual(len(self.canvas.objects()), 1)
        self.assertEqual(self.canvas.objects()[0]._start, QPoint(25, 25))
        self.drag(QPoint(60, 60), QPoint(100, 90))
        self.assertEqual(len(self.canvas.objects()), 2)

    def test_select_moves_an_unselected_shape_in_one_drag(self):
        self.drag(QPoint(20, 20), QPoint(100, 90))
        self.canvas.set_tool(ToolType.CIRCLE)
        self.canvas.set_tool(ToolType.SELECT)
        self.assertIsNone(self.canvas._selected)
        self.drag(QPoint(60, 55), QPoint(70, 65))
        self.assertEqual(self.canvas.objects()[0]._start, QPoint(30, 30))

    def test_pen_strokes_can_start_on_the_previous_stroke(self):
        self.canvas.set_tool(ToolType.FREEHAND)
        self.drag(QPoint(20, 20), QPoint(60, 60))
        self.drag(QPoint(60, 60), QPoint(90, 20))
        self.assertEqual(len(self.canvas.objects()), 2)

    def test_actual_size_view_shows_exact_pixels_and_scrolls(self):
        self.canvas.resize(180, 200)
        APP.processEvents()
        self.assertLess(self.canvas._scale, 1)
        self.assertIn("shrunk", self.canvas._zoom_badge.text())
        self.canvas.toggle_actual_size()
        self.assertEqual(self.canvas._image_rect.size(), self.canvas._pixmap.size())
        self.canvas._pan = QPoint(9999, 0)
        self.canvas._refresh_layout()
        self.assertEqual(self.canvas._image_rect.left(), 40)
        self.assertEqual(self.canvas._to_widget(QPoint(7, 9)) - self.canvas._image_rect.topLeft(),
                         QPoint(7, 9))
        self.canvas.toggle_actual_size()
        self.assertLess(self.canvas._scale, 1)

    def test_click_does_not_add_an_invisible_annotation(self):
        for tool in (ToolType.ARROW, ToolType.FREEHAND, ToolType.LINE):
            with self.subTest(tool=tool):
                self.canvas.set_tool(tool)
                QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton,
                                 pos=self.canvas._to_widget(QPoint(30, 30)))
                self.assertEqual(self.canvas.objects(), [])

    def test_escape_restores_a_move_in_progress(self):
        start = self.canvas._to_widget(QPoint(20, 20))
        end = self.canvas._to_widget(QPoint(80, 60))
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=end)
        original = self.canvas.objects()[0].bounding_rect()
        QTest.keyClick(self.canvas, Qt.Key.Key_V)
        center = self.canvas._to_widget(original.center())
        moved = center + QPoint(10, 10)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(self.canvas, moved)
        self.assertNotEqual(self.canvas.objects()[0].bounding_rect(), original)
        QTest.keyClick(self.canvas, Qt.Key.Key_Escape)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=moved)
        self.assertEqual(self.canvas.objects()[0].bounding_rect(), original)
        self.canvas.undo()
        self.assertEqual(self.canvas.objects(), [])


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
                    self.assertIn(other._saved_path.resolve().as_uri(), APP.clipboard().text())
                finally:
                    dispose(other)

    def test_inline_input_owns_clipboard_and_undo_shortcuts(self):
        self.editor._canvas._open_text_input(QPoint(200, 200), QPoint(20, 20))
        from PySide6.QtGui import QKeySequence, QShortcut
        shortcuts = self.editor.findChildren(QShortcut)
        self.assertTrue(all(not sc.isEnabled() for sc in shortcuts))
        self.editor._canvas._commit_text()
        self.assertTrue(all(sc.isEnabled() for sc in shortcuts))

    def test_undo_redo_buttons_follow_history(self):
        canvas = self.editor._canvas
        undo, redo = (self.editor._toolbar._history_buttons[k] for k in ("undo", "redo"))
        self.assertFalse(undo.isEnabled() or redo.isEnabled())
        canvas._objects.append(TextObject(QPoint(5, 5), "x"))
        canvas._record()
        self.assertTrue(undo.isEnabled())
        undo.click()
        self.assertEqual(canvas.objects(), [])
        self.assertFalse(undo.isEnabled())
        redo.click()
        self.assertEqual(len(canvas.objects()), 1)
        self.assertFalse(redo.isEnabled())
        undo.click()

    def test_close_confirms_unexported_annotations(self):
        self.editor._canvas._objects.append(TextObject(QPoint(5, 5), "keep me"))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.editor.close())
        self.editor._action_copy()
        with patch.object(QMessageBox, "question") as prompt:
            self.assertTrue(self.editor.close())
            prompt.assert_not_called()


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
        self.assertEqual(self.launcher._capture_timer.interval(), 0)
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

    def test_gnome_shortcut_timeout_is_reported(self):
        from devshot.utils.linux_install import LinuxInstallation

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.launcher._installation = LinuxInstallation(root / "app", root / "menu", root / "startup")
            with patch("devshot.main.linux_shortcut.available", return_value=True), patch(
                "devshot.main.linux_shortcut._gsettings", side_effect=subprocess.TimeoutExpired("gsettings", 5)
            ), patch("devshot.main.QMessageBox.warning") as warning:
                self.launcher.offer_shortcut(ask=False)
            warning.assert_called_once()
            self.assertIn("Could not set up", warning.call_args.args[2])

    def test_capture_failure_recovers_controls(self):
        self.launcher._capture_active = True
        with patch("devshot.main.ScreenshotEngine.grab_desktop", side_effect=RuntimeError("denied")):
            self.launcher._grab_and_show()
        self.assertFalse(self.launcher._capture_active)
        self.assertTrue(self.launcher._shot_btn.isEnabled())
        self.assertIn("denied", self.launcher._status.text())


class OverlayTests(unittest.TestCase):
    def setUp(self):
        screen = APP.primaryScreen()
        self.primary = ScreenFrame(screen, QRect(0, 0, 200, 160), image())
        self.other = ScreenFrame(screen, QRect(200, 0, 160, 128), image("red", dpr=1.25))
        self.overlay = DesktopOverlay(DesktopSnapshot((self.primary, self.other)))
        self.window = self.overlay._windows[0]

    def tearDown(self):
        self.overlay.cancel()
        dispose(self.overlay)

    def test_auto_repeat_release_does_not_interrupt_held_arrow(self):
        QTest.keyPress(self.window, Qt.Key.Key_Right)
        event = QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Right,
                          Qt.KeyboardModifier.NoModifier, "", True)
        self.window.keyReleaseEvent(event)
        self.assertIn(Qt.Key.Key_Right, self.overlay._held_keys)

    def test_focus_loss_resets_keyboard_state(self):
        QTest.keyPress(self.window, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
        self.window.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
        self.assertFalse(self.overlay._held_keys)
        self.assertFalse(self.overlay._ctrl)
        self.assertFalse(self.overlay._key_timer.isActive())

    def test_arrow_tap_adjusts_selection_once(self):
        before = QRect(self.overlay.selection)
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.overlay.selection, before.adjusted(0, 0, 2, 0))
        self.assertFalse(self.overlay._key_timer.isActive())

    def test_hold_accelerates_to_a_cap_and_crosses_the_monitor_edge(self):
        before = self.overlay.selection
        with patch("devshot.ui.overlay.monotonic", return_value=10):
            QTest.keyPress(self.window, Qt.Key.Key_Right)
        steps = []
        for now in (10.2, 10.7, 11.4, 12.0):
            width = self.overlay.selection.width()
            with patch("devshot.ui.overlay.monotonic", return_value=now):
                self.overlay._repeat_keys()
            steps.append(self.overlay.selection.width() - width)
        self.assertLess(steps[0], steps[1])
        self.assertLess(steps[1], steps[2])
        self.assertEqual(steps[2:], [64, 64])
        self.assertGreater(self.overlay.selection.right(), self.other.native_rect.left())
        self.assertEqual(self.overlay.selection.left(), before.left())
        QTest.keyRelease(self.window, Qt.Key.Key_Right)
        width = self.overlay.selection.width()
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.overlay.selection.width() - width, 2)
        results = []
        self.overlay.region_selected.connect(results.append)
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.assertEqual(results, [self.overlay.selection])

    def test_accelerated_shrink_stops_without_moving_the_opposite_edge(self):
        before = self.overlay.selection
        with patch("devshot.ui.overlay.monotonic", return_value=10):
            QTest.keyPress(self.window, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        with patch("devshot.ui.overlay.monotonic", return_value=12):
            self.overlay._repeat_keys()
            self.overlay._repeat_keys()
        self.assertEqual(self.overlay.selection.left(), before.left())
        self.assertEqual(self.overlay.selection.width(), 20)
