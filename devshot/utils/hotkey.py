"""Global hotkey registration — Stage 3.

The `keyboard` library runs its key-listener in a daemon thread.
We bridge it to Qt's event loop through a Signal: PySide6 automatically
queues cross-thread signal emissions, so Qt widgets are never touched from
the wrong thread.

Usage:
    mgr = GlobalHotkeyManager()
    mgr.activated.connect(some_slot)
    mgr.register()   # call after QApplication exists
    ...
    mgr.unregister() # call before exit (or connect to app.aboutToQuit)
"""

import keyboard
from PySide6.QtCore import QObject, Signal


class GlobalHotkeyManager(QObject):
    """Registers Ctrl+Shift+S OS-wide and emits `activated` on the Qt thread."""

    activated = Signal()

    _HOTKEY = "ctrl+alt+s"

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._registered = False

    # ── Public API ───────────────────────────────────────────────────────

    def register(self) -> bool:
        """Attempt to register the global hotkey.

        Returns True on success, False if the OS/permissions denied it.
        (On Linux, the `keyboard` lib may need the user to be in the
        `input` group or be run with elevated privileges.)
        """
        if self._registered:
            return True
        try:
            keyboard.add_hotkey(self._HOTKEY, self._on_hotkey, suppress=True)
            self._registered = True
            print("[hotkey] Ctrl+Alt+S registered system-wide.")
            return True
        except Exception as exc:
            print(f"[hotkey] Warning — could not register global hotkey: {exc}")
            return False

    def unregister(self) -> None:
        """Remove the global hotkey listener (safe to call multiple times)."""
        if not self._registered:
            return
        try:
            keyboard.remove_hotkey(self._HOTKEY)
            print("[hotkey] Ctrl+Alt+S unregistered.")
        except Exception:
            pass
        self._registered = False

    # ── Internal ─────────────────────────────────────────────────────────

    def _on_hotkey(self) -> None:
        # Runs in the keyboard library's background thread.
        # Qt's signal machinery auto-queues this to the main thread.
        print(f"[hotkey] Global hotkey {self._HOTKEY} pressed → activating capture")
        self.activated.emit()
