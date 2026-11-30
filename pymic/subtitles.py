# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Loopback subtitle page and one-way stream of replaceable snapshots."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import re
import threading
from time import monotonic

from .settings_manager import write_json_atomic

ROOT = Path(__file__).resolve().parent.parent / "web" / "subtitle"
DEFAULT_STYLE = dict(
    font="Meiryo",
    size=48,
    color="#ffffff",
    outline="#000000",
    width=2,
    background="#000000",
    opacity=0,
    align="center",
    duration=5,
)
logger = logging.getLogger(__name__)


def validate(style):
    result = {**DEFAULT_STYLE, **style}
    for name, low, high in (
        ("size", 8, 200),
        ("width", 0, 16),
        ("opacity", 0, 100),
        ("duration", 1, 120),
    ):
        value = result[name]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} は {low}〜{high} の整数で指定してください")
    if result["align"] not in ("left", "center", "right"):
        raise ValueError("配置を確認してください")
    if (
        not isinstance(result["font"], str)
        or not 1 <= len(result["font"].strip()) <= 100
    ):
        raise ValueError("フォント名を確認してください")
    for key in ("color", "outline", "background"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(result[key])):
            raise ValueError("色の値を確認してください")
    return {key: result[key] for key in DEFAULT_STYLE}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(2)
        return client, address


class SubtitleHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        owner = self.server.owner
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        assets = {
            "/subtitle": ("subtitle.html", "text/html; charset=utf-8"),
            "/subtitle.css": ("subtitle.css", "text/css"),
            "/subtitle.js": ("subtitle.js", "text/javascript"),
        }
        if self.path in assets:
            filename, mime = assets[self.path]
            try:
                data = (ROOT / filename).read_bytes()
            except OSError:
                logger.exception("Missing subtitle asset")
                self.send_error(500)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        elif self.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            revision = -1
            try:
                while True:
                    with owner.changed:
                        owner.changed.wait_for(
                            lambda: (
                                owner.revision != revision
                                or owner.server is not self.server
                            ),
                            1,
                        )
                        if owner.server is not self.server:
                            return
                        payload = (
                            owner.snapshot() if revision != owner.revision else None
                        )
                        revision = owner.revision
                    message = (
                        "data: " + json.dumps(payload)
                        if payload is not None
                        else ": heartbeat"
                    )
                    self.wfile.write((message + "\n\n").encode())
                    self.wfile.flush()
            except OSError:
                return
        else:
            self.send_error(404)


class Subtitles:
    def __init__(self, path, port=8765):
        self.path, self.port = path, port
        self.changed = threading.Condition()
        self.server = self.thread = None
        self.revision = 0
        self.text = ""
        self.started = 0
        self.style = DEFAULT_STYLE.copy()
        self.error = ""
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.configure(saved["enabled"], saved["style"], save=False)
        except FileNotFoundError:
            pass
        except (KeyError, ValueError, TypeError, OSError) as exc:
            self.error = str(exc)
            logger.warning("Subtitle settings: %s", exc)

    def snapshot(self):
        remaining = max(0, self.started + self.style["duration"] - monotonic())
        return dict(
            text=self.text if remaining else "",
            remaining_ms=int(remaining * 1000),
            style=self.style,
        )

    def publish(self, text):
        with self.changed:
            if self.server is None:
                return
            self.text, self.started = text, monotonic()
            self.revision += 1
            self.changed.notify_all()

    def configure(self, enabled, style, *, save=True):
        style = validate(style)
        if type(enabled) is not bool:
            raise ValueError("字幕配信の設定を確認してください")
        if enabled and self.server is None:
            try:
                server = LocalServer(("127.0.0.1", self.port), SubtitleHandler)
            except OSError as exc:
                self.error = f"字幕ポート {self.port} を開けません ({exc})"
                logger.warning("%s", self.error)
                raise OSError(self.error) from exc
            server.owner = self
            self.server = server
            self.thread = threading.Thread(
                target=server.serve_forever, args=(0.05,), name="obs-subtitles"
            )
            self.thread.start()
            logger.info("Started subtitle server on port %s", server.server_port)
        elif not enabled:
            self.close()
        with self.changed:
            if not self.snapshot()["text"]:
                self.text = ""
            self.style = style
            self.revision += 1
            self.changed.notify_all()
        self.error = ""
        if save:
            write_json_atomic(self.path, dict(enabled=enabled, style=style))

    def status(self):
        port = self.server.server_port if self.server else self.port
        return dict(
            enabled=self.server is not None,
            style=self.style,
            url=f"http://127.0.0.1:{port}/subtitle",
            message=self.error,
        )

    def close(self):
        with self.changed:
            server, self.server = self.server, None
            self.text = ""
            self.changed.notify_all()
        if server is not None:
            server.shutdown()
            server.server_close()
            self.thread.join()
            self.thread = None
            logger.info("Stopped subtitle server")
