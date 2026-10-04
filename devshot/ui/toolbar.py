"""Annotation toolbar — Stages 4, 6 & 7.

A compact, Apple-inspired pill bar pinned to the bottom of the editor
window.  Shows all tool buttons with their keyboard shortcut labels,
highlights the active tool with the accent colour, and shows editor-level
keyboard hints on the left side.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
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
    action_triggered = Signal(str)       # 'copy', 'save', 'copy_save'

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[ToolType, QPushButton] = {}
        self._active  = ToolType.RECT
        self._setup_ui()

    # ── UI construction ───────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setFixedHeight(52)
        self.setStyleSheet(
            f"background: {_SURFACE};"
            f"border-top: 1px solid {_BORDER};"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(20, 8, 20, 8)
        row.setSpacing(4)

        # ── Left: active tool name ───────────────────────────────────────
        self._tool_label = QLabel("Rectangle")
        self._tool_label.setFont(QFont(_FONT, 9, QFont.Weight.Bold))
        self._tool_label.setStyleSheet(
            f"color: {_ACCENT}; background: transparent; min-width: 80px;"
        )
        row.addWidget(self._tool_label)

        # ── Center: tool buttons ─────────────────────────────────────────
        row.addStretch()

        for tool, symbol, key, tip, enabled in _TOOLS:
            btn = QPushButton(f"{symbol}  {key}")
            btn.setToolTip(tip)
            btn.setFixedSize(46, 34)
            btn.setFont(QFont(_FONT, 9, QFont.Weight.Bold))
            btn.setCursor(
                Qt.CursorShape.PointingHandCursor if enabled
                else Qt.CursorShape.ForbiddenCursor
            )
            btn.setEnabled(enabled)
            btn.clicked.connect(lambda _checked, t=tool: self._on_click(t))
            self._buttons[tool] = btn
            row.addWidget(btn)

        row.addStretch()

        # ── Right: output action buttons ──────────────────────────────────
        _actions = [
            ("copy",      "📋 Copy",      "Copy to clipboard  (Ctrl+C)"),
            ("save",      "💾 Save",      "Save to file  (Ctrl+S)"),
            ("copy_save", "↩ Copy+Save",  "Copy & save  (Enter)"),
        ]
        for action_id, label, tip in _actions:
            btn = QPushButton(label)
            btn.setToolTip(tip)
            btn.setFixedHeight(32)
            btn.setFont(QFont(_FONT, 8, QFont.Weight.Bold))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{"
                f"  background: #252535; color: {_TEXT};"
                f"  border: 1px solid {_BORDER}; border-radius: 6px;"
                f"  padding: 0 10px;"
                f"  font-family: '{_FONT}'; font-size: 8px; font-weight: 700;"
                f"}}"
                f"QPushButton:hover {{ background: #3a3a52; color: #ffffff; }}"
                f"QPushButton:pressed {{ background: {_ACCENT}; color: #ffffff; }}"
            )
            btn.clicked.connect(
                lambda _checked, aid=action_id: self.action_triggered.emit(aid)
            )
            row.addWidget(btn)

        self._refresh_styles()

    # ── Slots ─────────────────────────────────────────────────────────────

    def _on_click(self, tool: ToolType) -> None:
        self.set_active(tool)
        self.tool_changed.emit(tool)

    # ── Public API ────────────────────────────────────────────────────────

    def set_active(self, tool: ToolType) -> None:
        """Highlight the given tool button as active."""
        self._active = tool
        # Update the active tool label text
        for t, _sym, _key, tip, _en in _TOOLS:
            if t == tool:
                label = tip.split("(")[0].strip()
                self._tool_label.setText(label)
                break
        self._refresh_styles()

    # ── Style helpers ─────────────────────────────────────────────────────

    def _refresh_styles(self) -> None:
        for tool, btn in self._buttons.items():
            active = (tool == self._active)
            enabled = btn.isEnabled()
            bg  = _ACCENT if active else "transparent"
            fg  = "#ffffff" if active else (_MUTED if not enabled else "#888899")
            bdr = _ACCENT if active else "transparent"
            hbg = "#a93226" if active else "#252535"
            btn.setStyleSheet(
                f"QPushButton {{"
                f"  background: {bg}; color: {fg};"
                f"  border: 1px solid {bdr}; border-radius: 6px;"
                f"  font-family: '{_FONT}'; font-size: 9px; font-weight: 700;"
                f"}}"
                f"QPushButton:hover:enabled {{ background: {hbg}; color: #ffffff; }}"
                f"QPushButton:disabled {{ opacity: 0.35; }}"
            )
