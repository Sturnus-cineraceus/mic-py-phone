# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path
import logging
from logging.handlers import RotatingFileHandler
import webview

from .api import Api
from .desktop import DesktopControls
from .model_manager import application_directory
from .version import get_build_info


def _configure_logging():
    try:
        root = logging.getLogger()
        # avoid double-configuring if already set up
        if root.handlers:
            return
        # ensure logs dir exists at repo root
        logs_dir = application_directory() / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_file = logs_dir / "pymic.log"

        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

        fh = RotatingFileHandler(
            str(log_file), maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        fh.setLevel(logging.DEBUG)

        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        ch.setLevel(logging.INFO)

        root.setLevel(logging.DEBUG)
        root.addHandler(fh)
        root.addHandler(ch)
    except Exception:
        # best-effort only; do not crash the app if logging setup fails
        pass


def main():
    # configure logging early so modules can log failures to file
    _configure_logging()
    logging.getLogger(__name__).info("Application build: %s", get_build_info())

    # web directory lives at repository root; go up one level from this package
    html_path = Path(__file__).parent.parent / "web" / "index.html"
    url = html_path.resolve().as_uri()
    api = Api()
    api._window = webview.create_window(
        "pymic", url, width=900, height=700, min_size=(520, 480), js_api=api
    )
    desktop = api._desktop = DesktopControls(api, api._window)
    api._window.events.closing += desktop.on_closing
    try:
        webview.start(desktop.start)
    finally:
        desktop.stopping.set()
        try:
            api._close()
        finally:
            desktop.close()


if __name__ == "__main__":
    main()
