"""Глобальные горячие клавиши Windows: Ctrl+Alt+M / Ctrl+Alt+N / Ctrl+Alt+H."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

HOTKEYS = {
    1: ("Ctrl+Alt+M", "Быстрый доход"),
    2: ("Ctrl+Alt+N", "Быстрый расход"),
    3: ("Ctrl+Alt+H", "Показать/скрыть оверлей"),
}


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey):
        super().__init__()
        self.on_hotkey = on_hotkey
        self.registered = []
        self.failed = []

    def register(self):
        user32 = ctypes.windll.user32
        keys = {1: 0x4D, 2: 0x4E, 3: 0x48}
        for hotkey_id, vk in keys.items():
            if user32.RegisterHotKey(None, hotkey_id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
                self.registered.append(hotkey_id)
            else:
                self.failed.append(hotkey_id)

    def unregister(self):
        try:
            user32 = ctypes.windll.user32
            for hotkey_id in self.registered:
                user32.UnregisterHotKey(None, hotkey_id)
        except Exception:
            pass
        self.registered = []

    def nativeEventFilter(self, event_type, message):
        try:
            if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self.on_hotkey(int(msg.wParam))
                    return True, 0
        except Exception:
            pass
        return False, 0
