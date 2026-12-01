# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""System tray, desktop preferences and serialized native desktop actions."""

import ctypes
from ctypes import wintypes
import json
import logging
import queue
import sys
import threading

from .hotkeys import ACTIONS, WindowsHotkeys, parse_shortcut
from ..paths import application_directory
from ..config.settings import write_json_atomic


logger = logging.getLogger(__name__)


class DesktopControls:
    def __init__(self, api, window, path=None):
        self.api, self.window = api, window
        self.path = path or application_directory() / ".pymic_data" / "desktop.json"
        self.commands = queue.Queue(maxsize=16)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.icon = None
        self.tray_thread = None
        self.tray_initialised = threading.Event()
        self.hidden = False
        self.exiting = False
        self.tray_ready = False
        self.error = ""
        self.errors = {}
        self.close_to_tray = False
        self.shortcuts = {action: "" for action in ACTIONS}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.close_to_tray, self.shortcuts = self._validate(data)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as exc:
            self.error = f"デスクトップ設定を読み込めませんでした ({exc})"

    @staticmethod
    def _validate(data):
        if not isinstance(data, dict) or type(data.get("close_to_tray")) is not bool:
            raise ValueError("閉じる操作の設定を確認してください")
        keys = data.get("shortcuts")
        if not isinstance(keys, dict) or keys.keys() != ACTIONS.keys():
            raise ValueError("ホットキー設定を確認してください")
        seen = set()
        for action, key in keys.items():
            if key == "":
                continue
            parsed = parse_shortcut(key)
            if parsed in seen:
                raise ValueError(f"{ACTIONS[action]}のホットキーが重複しています")
            seen.add(parsed)
        return data["close_to_tray"], dict(keys)

    def start(self):
        with self.lock:
            if (
                sys.platform == "win32"
                and self.thread is None
                and not self.stopping.is_set()
            ):
                self.thread = threading.Thread(target=self._run, name="lsg-desktop")
                self.thread.start()

    def close(self):
        self.stopping.set()
        with self.lock:
            thread = self.thread
        if thread is not None:
            thread.join()

    def on_closing(self):
        if self.close_to_tray and self.tray_ready and not self.exiting:
            try:
                self._enqueue("hide")
            except RuntimeError as exc:
                self.error = str(exc)
            return False
        self.exiting = True
        self.stopping.set()
        return True

    def configure(self, data):
        if sys.platform != "win32":
            raise ValueError("デスクトップ設定には Windows が必要です")
        close_to_tray, shortcuts = self._validate(data)
        with self.lock:
            self._enqueue("configure")
            write_json_atomic(
                self.path, dict(close_to_tray=close_to_tray, shortcuts=shortcuts)
            )
            self.close_to_tray, self.shortcuts = close_to_tray, shortcuts
            self.error = ""

    def status(self):
        return dict(
            **self.api._activity(include_record_elapsed=True),
            supported=sys.platform == "win32",
            tray=self.tray_ready,
            close_to_tray=self.close_to_tray,
            shortcuts=self.shortcuts,
            hotkey_errors=self.errors,
            desktop_error=self.error,
        )

    def _enqueue(self, action):
        if self.stopping.is_set():
            raise RuntimeError("アプリを終了しています")
        try:
            self.commands.put_nowait(action)
        except queue.Full as exc:
            raise RuntimeError("操作の完了を待ってください") from exc

    def _prepare_tray(self):
        import pystray
        from PIL import Image, ImageDraw

        def icon_image(color):
            image = Image.new("RGBA", (64, 64))
            draw = ImageDraw.Draw(image)
            draw.ellipse((3, 3, 61, 61), fill=color)
            draw.rounded_rectangle((26, 12, 38, 36), radius=6, fill="white")
            draw.arc((20, 22, 44, 43), 0, 180, fill="white", width=3)
            draw.line((32, 43, 32, 51), fill="white", width=3)
            return image

        self.images = {
            "idle": icon_image("#353e50"),
            "active": icon_image("#096b74"),
            "record": icon_image("#b3213c"),
        }

        def item(action, label, default=False):
            return pystray.MenuItem(
                label, lambda icon, item: self._enqueue(action), default=default
            )

        self.icon = pystray.Icon(
            "Live Subtitle Generator",
            self.images["idle"],
            "Live Subtitle Generator",
            menu=pystray.Menu(
                item("window", "ウィンドウを表示／非表示", True),
                pystray.Menu.SEPARATOR,
                item("bypass", "バイパスを開始／停止"),
                item("mute", "モニターのミュートを切り替え"),
                item("record", "録音を開始／停止"),
                item("transcription", "文字起こしを ON／OFF"),
                pystray.Menu.SEPARATOR,
                item("quit", "Live Subtitle Generator を終了"),
            ),
        )

        def setup(icon):
            try:
                if not self.stopping.is_set():
                    icon.visible = True
                    self.tray_ready = True
            except Exception as exc:
                self.error = str(exc)
                logger.exception("Could not show the tray icon")
            finally:
                self.tray_initialised.set()

        self.tray_thread = threading.Thread(
            target=self.icon.run,
            args=(setup,),
            name="lsg-tray",
            daemon=True,
        )
        self.tray_thread.start()

    def _run(self):
        hotkeys = None
        try:
            try:
                self._prepare_tray()
            except Exception as exc:
                logger.exception("Unable to start system tray")
                self.error = str(exc)
            hotkeys = WindowsHotkeys()
            with self.lock:
                self.errors = hotkeys.configure(self.shortcuts)
            previous = None
            while not self.stopping.is_set():
                try:
                    action = self.commands.get(timeout=0.15)
                except queue.Empty:
                    action = None
                if action == "configure":
                    with self.lock:
                        self.errors = hotkeys.configure(self.shortcuts)
                elif action:
                    self._perform(action)
                for action in hotkeys.poll():
                    if not self.stopping.is_set():
                        self._perform(action)
                if self.tray_ready and not self.stopping.is_set():
                    activity = self.api._activity()
                    if activity != previous:
                        self._update_tray(activity, previous)
                        previous = activity
        except Exception as exc:
            logger.exception("Desktop controls failed")
            self.error = str(exc)
        finally:
            if hotkeys is not None:
                hotkeys.close()
            if self.tray_thread is not None:
                if self.tray_initialised.wait(1):
                    # End a native modal popup before stopping pystray's loop.
                    menu = getattr(self.icon, "_menu_hwnd", None)
                    if menu:
                        ctypes.windll.user32.PostMessageW(
                            wintypes.HWND(menu), 0x001F, 0, 0
                        )
                    self.icon.stop()
                self.tray_thread.join(timeout=2)
                if self.tray_thread.is_alive():
                    logger.warning("Tray did not stop within two seconds")
            self.tray_ready = False

    def _update_tray(self, activity, previous):
        labels = {
            "recording": "録音中",
            "transcribing": "文字起こし中",
            "running": "バイパス中",
            "muted": "モニター消音",
            "converting": "MP3 変換中",
        }
        active = [label for key, label in labels.items() if activity[key]]
        title = "Live Subtitle Generator • " + " / ".join(active or ["停止中"])
        color = "record" if activity["recording"] else "active" if active else "idle"
        self.icon.title = title
        self.icon.icon = self.images[color]
        if self.hidden and previous is not None:
            for key in ("record_error", "asr_error", "stream_error"):
                if activity[key] and activity[key] != previous[key]:
                    self.icon.notify(activity[key][:240], "Live Subtitle Generator")

    def _perform(self, action):
        try:
            result = self._action(action) or {}
            error = result.get("error") or result.get("warning")
            if error:
                raise RuntimeError(error)
        except Exception as exc:
            self.error = str(exc)
            logger.warning("Desktop action %s failed: %s", action, exc)
            if self.tray_ready:
                self.icon.notify(str(exc)[:240], "Live Subtitle Generator")

    def _action(self, action):
        if action == "quit":
            self.exiting = True
            self.window.destroy()
        elif action == "hide" or (action == "window" and not self.hidden):
            if not self.tray_ready and not self.hidden:
                raise RuntimeError("通知領域のアイコンを利用できません")
            self.window.hide()
            self.hidden = True
            if self.tray_ready:
                if (
                    self.api._activity()["recording"]
                    or self.api._activity()["transcribing"]
                ):
                    self.icon.notify(
                        self.icon.title,
                        "Live Subtitle Generator はバックグラウンドで動作中",
                    )
        elif action == "window":
            self.window.show()
            self.hidden = False
        elif action == "mute":
            return self.api._toggle_mute()
        elif action == "bypass":
            method = (
                self.api.stop_bypass
                if self.api.is_running()["running"]
                else self.api.start_bypass
            )
            return method()
        elif action == "record":
            if self.api._recorder.is_recording():
                return self.api.stop_record()
            if self.api._recorder.status()["converting"]:
                raise RuntimeError("MP3 変換の完了を待ってください")
            if self.hidden:
                self._action("window")
            dialog = self.api.open_save_file_dialog()
            if dialog.get("path") and not self.stopping.is_set():
                return self.api.start_record(dialog["path"])
            return dialog
        elif action == "transcription":
            return self.api.transcription("toggle_desktop")
