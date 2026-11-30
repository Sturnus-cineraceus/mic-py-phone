# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Windows global shortcuts using thread-local RegisterHotKey."""

import ctypes
from ctypes import wintypes
import string


ACTIONS = {
    "bypass": "マイク音声処理",
    "mute": "モニターのミュート",
    "record": "録音",
    "transcription": "文字起こし",
    "window": "ウィンドウの表示",
}
MODIFIERS = {"ALT": 1, "CTRL": 2, "SHIFT": 4, "WIN": 8}
KEYS = {key: ord(key) for key in string.ascii_uppercase + string.digits}
KEYS.update({f"F{i}": 0x6F + i for i in range(1, 25)})
KEYS.update(
    {
        "SPACE": 0x20,
        "HOME": 0x24,
        "END": 0x23,
        "PAGEUP": 0x21,
        "PAGEDOWN": 0x22,
        "INSERT": 0x2D,
        "DELETE": 0x2E,
        "LEFT": 0x25,
        "UP": 0x26,
        "RIGHT": 0x27,
        "DOWN": 0x28,
    }
)


def parse_shortcut(text):
    if not isinstance(text, str):
        raise ValueError("キーの組み合わせを入力してください")
    parts = [part.strip().upper() for part in text.split("+")]
    modifiers, key = parts[:-1], parts[-1]
    if (
        not modifiers
        or len(set(modifiers)) != len(modifiers)
        or any(part not in MODIFIERS for part in modifiers)
        or key not in KEYS
        or key == "F12"
    ):
        raise ValueError(
            "Ctrl+Alt+M など、修飾キーとキーを指定してください。F12 は予約済みです"
        )
    return sum(MODIFIERS[part] for part in modifiers), KEYS[key]


class WindowsHotkeys:
    """Create, poll and release on the same thread as the registered shortcuts."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.message = wintypes.MSG()
        self.registered = {}

    def configure(self, shortcuts):
        parsed = {
            action: parse_shortcut(key) for action, key in shortcuts.items() if key
        }
        # Keep unchanged registrations and retire moved bindings before registering
        # replacements. This supports swapping two bindings.
        for identifier, (action, binding) in list(self.registered.items()):
            if parsed.get(action) != binding:
                self.user32.UnregisterHotKey(None, identifier)
                del self.registered[identifier]
        # Stale messages for retired identifiers cannot trigger their replacements.
        self.poll()
        errors = {}
        for identifier, action in enumerate(ACTIONS, 1):
            if action in parsed and identifier not in self.registered:
                modifiers, key = parsed[action]
                if self.user32.RegisterHotKey(
                    None, identifier, modifiers | 0x4000, key
                ):
                    self.registered[identifier] = (action, parsed[action])
                else:
                    code = ctypes.get_last_error()
                    errors[action] = (
                        "他のアプリが使用しています"
                        if code == 1409
                        else f"登録に失敗しました (Windows {code})"
                    )
        return errors

    def poll(self):
        actions = []
        while self.user32.PeekMessageW(
            ctypes.byref(self.message), None, 0x312, 0x312, 1
        ):
            binding = self.registered.get(self.message.wParam)
            if binding:
                actions.append(binding[0])
        return actions

    def close(self):
        for identifier in self.registered:
            self.user32.UnregisterHotKey(None, identifier)
        self.registered.clear()
