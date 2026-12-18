"""System-wide Ctrl+Alt+S on Windows through the Win32 RegisterHotKey API.

RegisterHotKey asks Windows to post WM_HOTKEY for one key combination only, so
Devshot never sees any other keystroke (unlike a low-level keyboard hook). If
another application already owns Ctrl+Alt+S, registration fails cleanly and
that application keeps working.

Linux uses a desktop shortcut that runs `Devshot --capture` instead.

Usage:
    mgr = GlobalHotkeyManager()
    mgr.activated.connect(some_slot)
    mgr.register()   # call after QApplication exists
    ...
    mgr.unregister() # call before exit (or connect to app.aboutToQuit)
"""

import sys
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

_WM_HOTKEY = 0x0312
_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_NOREPEAT = 0x4000  # Holding the keys does not fire repeatedly.
_VK_S = 0x53
_HOTKEY_ID = 0xD5  # Any id in 0x0000–0xBFFF, unique within this process.


class _HotkeyFilter(QAbstractNativeEventFilter):
    """Receives WM_HOTKEY from the Qt event loop on the GUI thread."""

    def __init__(self, callback) -> None:
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == _WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                self._callback()
                return True, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    """Windows hotkey; Linux uses a desktop shortcut invoking --capture."""

    activated = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._registered = False
        self._last_activation = 0.0
        self._filter: _HotkeyFilter | None = None

    # ── Public API ───────────────────────────────────────────────────────

    def register(self) -> bool:
        """Attempt to register the global hotkey.

        Returns True on success, False if another app owns the keys or the
        platform has no global hotkey API. Linux returns False; use a desktop shortcut.
        """
        if self._registered:
            return True
        if sys.platform != "win32":
            return False
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.RegisterHotKey.restype = wintypes.BOOL
        # A NULL window posts WM_HOTKEY to this (the GUI) thread's message queue.
        if not user32.RegisterHotKey(None, _HOTKEY_ID, _MOD_CONTROL | _MOD_ALT | _MOD_NOREPEAT, _VK_S):
            print(f"[hotkey] Ctrl+Alt+S is unavailable (Windows error {ctypes.get_last_error()}).")
            return False
        self._filter = _HotkeyFilter(self._on_hotkey)
        QCoreApplication.instance().installNativeEventFilter(self._filter)
        self._registered = True
        return True

    def unregister(self) -> None:
        """Release the global hotkey (safe to call multiple times)."""
        if not self._registered:
            return
        import ctypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.UnregisterHotKey(None, _HOTKEY_ID)
        app = QCoreApplication.instance()
        if app is not None and self._filter is not None:
            app.removeNativeEventFilter(self._filter)
        self._filter = None
        self._registered = False

    # ── Internal ─────────────────────────────────────────────────────────

    def _on_hotkey(self) -> None:
        now = time.monotonic()
        if now - self._last_activation < 0.3:
            return
        self._last_activation = now
        self.activated.emit()
