"""Best-effort activation with Windows-only foreground handling."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget


def activate_window(window: QWidget, target: QWidget | None = None) -> None:
    window.raise_()
    window.activateWindow()
    (target if target is not None else window).setFocus(Qt.FocusReason.OtherFocusReason)
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    # Explicit pointer-sized signatures matter for 64-bit HWNDs.
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    hwnd = int(window.winId())
    foreground = user32.GetForegroundWindow()
    thread = user32.GetWindowThreadProcessId(foreground, None)
    own_thread = kernel32.GetCurrentThreadId()
    attached = bool(thread and thread != own_thread and
                    user32.AttachThreadInput(thread, own_thread, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(thread, own_thread, False)


def disable_window_animations(window: QWidget) -> None:
    """Stop Windows from fading a window in and out (DWM transitions)."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    dwm_transitions_force_disabled = 3
    try:
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
    except (AttributeError, OSError):
        return
    set_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    set_attribute.restype = ctypes.c_long
    disabled = wintypes.BOOL(True)
    set_attribute(int(window.winId()), dwm_transitions_force_disabled,
                  ctypes.byref(disabled), ctypes.sizeof(disabled))
