"""Annotation toolbar — Stages 4, 6 & 7.

A compact, Apple-inspired pill bar pinned to the bottom of the editor
window.  Shows all tool buttons with their keyboard shortcut labels,
highlights the active tool with the accent colour, and groups export actions
on the right.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from devshot.core.objects import ToolType


# ── Design tokens ─────────────────────────────────────────────────────────────

_ACCENT  = "#C0392B"
_SURFACE = "#16161e"
_BORDER  = "#252535"
_TEXT    = "#e8e8f0"
_MUTED   = "#555570"
_FONT    = "Segoe UI"


# ── Tool manifest ─────────────────────────────────────────────────────────────
# (ToolType, symbol, shortcut key, tooltip, enabled-in-stage)

_TOOLS: list[tuple[ToolType, str, str, str, bool]] = [
    (ToolType.SELECT,    "↖",  "V", "Select, move, or resize", True),
    (ToolType.RECT,      "▭",  "R", "Rectangle",        True),
    (ToolType.CIRCLE,    "◯",  "C", "Circle / Ellipse", True),
    (ToolType.ARROW,     "↗",  "A", "Arrow",            True),
    (ToolType.LINE,      "╱",  "L", "Line",             True),
    (ToolType.FREEHAND,  "✏",  "F", "Freehand pen",     True),
    (ToolType.TEXT,      "T",  "T", "Text",             True),   # Stage 6
    (ToolType.BLUR,      "◈",  "B", "Blur",             True),   # Stage 7
    (ToolType.HIGHLIGHT, "▨",  "H", "Highlight",        True),   # Stage 7
]


# ── Toolbar widget ────────────────────────────────────────────────────────────

class AnnotationToolbar(QWidget):
    """Compact pill toolbar shown at the bottom of the EditorWindow.

    Signals:
        tool_changed(ToolType)  emitted when the user selects a tool.
    """

    tool_changed     = Signal(object)   # ToolType
    action_triggered = Signal(str)       # 'undo', 'redo', 'copy', 'save', 'copy_save'

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[ToolType, QPushButton] = {}
        self._export_hints: list[QLabel] = []
        self._history_buttons: dict[str, QPushButton] = {}
        self._setup_ui()

    # ── UI construction ───────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setObjectName("annotationToolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget#annotationToolbar {{ background: {_SURFACE};"
            f" border-top: 1px solid {_BORDER}; }}"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(12)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        group = QButtonGroup(self)
        for tool, symbol, key, tip, enabled in _TOOLS:
            btn = QPushButton(f"{symbol}  {key}")
            description = f"{tip} ({key})"
            if tool == ToolType.HIGHLIGHT:
                description += " — drag on the image to highlight an area"
            btn.setToolTip(description)
            btn.setAccessibleName(tip)
            btn.setFixedSize(42, 34)
            btn.setFont(QFont(_FONT, 9, QFont.Weight.Bold))
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(
                Qt.CursorShape.PointingHandCursor if enabled
                else Qt.CursorShape.ForbiddenCursor
            )
            btn.setEnabled(enabled)
            btn.clicked.connect(lambda _checked, t=tool: self.tool_changed.emit(t))
            group.addButton(btn)
            self._buttons[tool] = btn
            tools.addWidget(btn)

        row.addLayout(tools)
        row.addStretch()

        # ── Right: output action buttons ──────────────────────────────────
        actions = QHBoxLayout()
        actions.setSpacing(6)
        toolbar_actions = (
            ("undo", "Undo", "Undo the last change", "Ctrl+Z"),
            ("redo", "Redo", "Redo the last undone change", "Ctrl+Y"),
            ("copy", "Copy", "Copy to clipboard and keep editing", "Ctrl+C"),
            ("save", "Save", "Save a PNG and close", "Ctrl+S"),
            ("copy_save", "Copy + Save", "Copy, save a PNG, and close", "Enter"),
        )
        for action_id, label, description, shortcut in toolbar_actions:
            btn = QPushButton(label)
            btn.setToolTip(f"{description} ({shortcut})")
            btn.setAccessibleDescription(f"{description} ({shortcut})")
            btn.setFixedHeight(34)
            action_font = QFont(_FONT)
            action_font.setPixelSize(12)
            action_font.setWeight(QFont.Weight.DemiBold)
            btn.setFont(action_font)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            hint = QLabel("↵ Enter" if shortcut == "Enter" else shortcut, btn)
            hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            hint.setStyleSheet(
                f"QLabel {{ color: #b3b3c5; font-family: '{_FONT}';"
                " font-size: 10px; font-weight: 400; }"
                "QLabel:disabled { color: #737386; }"
            )
            self._export_hints.append(hint)
            content = QHBoxLayout(btn)
            content.setContentsMargins(10, 0, 10, 0)
            content.addStretch()
            content.addWidget(hint, alignment=Qt.AlignmentFlag.AlignVCenter)

            # Leave room for the shortcut without changing the button's hit area.
            right_padding = hint.sizeHint().width() + 22
            label_width = QFontMetrics(action_font).horizontalAdvance(label)
            btn.setFixedWidth(label_width + right_padding + 14)
            primary = action_id == "copy_save"
            fill = "#2c2c3c" if primary else "#20202c"
            border = "#414154" if primary else "#303040"
            btn.setStyleSheet(
                f"QPushButton {{"
                f"  background: {fill}; color: {_TEXT};"
                f"  border: 1px solid {border}; border-radius: 6px;"
                f"  text-align: left; padding: 0 {right_padding}px 0 10px;"
                f"}}"
                "QPushButton:hover:enabled { background: #37374a; }"
                "QPushButton:pressed:enabled { background: #1c1c28; }"
                "QPushButton:focus { border-color: #9696ae; }"
                "QPushButton:disabled { color: #88889b; }"
            )
            btn.clicked.connect(
                lambda _checked, aid=action_id: self.action_triggered.emit(aid)
            )
            if action_id in ("undo", "redo"):
                # Canvas keys keep working after a click, and a button that
                # becomes disabled cannot strand the keyboard focus.
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self._history_buttons[action_id] = btn
            actions.addWidget(btn)
            if action_id == "redo":
                actions.addSpacing(12)
        row.addLayout(actions)

        self._style_tool_buttons()
        self.set_active(ToolType.RECT)
        self.set_history_enabled(False, False)

    # ── Public API ────────────────────────────────────────────────────────

    def set_active(self, tool: ToolType) -> None:
        """Highlight the given tool button as active."""
        button = self._buttons.get(tool)
        if button is not None:
            button.setChecked(True)

    def set_history_enabled(self, can_undo: bool, can_redo: bool) -> None:
        """Enable Undo/Redo only when there is something to undo/redo."""
        self._history_buttons["undo"].setEnabled(can_undo)
        self._history_buttons["redo"].setEnabled(can_redo)

    def set_export_shortcuts_enabled(self, enabled: bool) -> None:
        """Reflect whether the editor can currently use the shown shortcuts."""
        for hint in self._export_hints:
            hint.setEnabled(enabled)

    # ── Style helpers ─────────────────────────────────────────────────────

    def _style_tool_buttons(self) -> None:
        for btn in self._buttons.values():
            btn.setStyleSheet(
                f"QPushButton {{"
                f"  background: transparent; color: #888899;"
                f"  border: 1px solid transparent; border-radius: 6px;"
                f"  font-family: '{_FONT}'; font-size: 11px; font-weight: 700;"
                f"}}"
                f"QPushButton:hover:enabled {{ background: #252535; color: #ffffff; }}"
                f"QPushButton:checked {{ background: {_ACCENT}; color: #ffffff; }}"
                f"QPushButton:checked:hover:enabled {{ background: #a93226; }}"
                f"QPushButton:focus {{ border-color: #888899; }}"
                f"QPushButton:disabled {{ color: {_MUTED}; }}"
            )
