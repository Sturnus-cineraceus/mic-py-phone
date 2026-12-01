# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import logging
from logging.handlers import RotatingFileHandler

import webview

from .about import APP_NAME
from .api import Api
from .desktop.controls import DesktopControls
from .paths import RESOURCE_ROOT, application_directory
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
        log_file = logs_dir / "live-subtitle-generator.log"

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
    build_info = get_build_info()
    logging.getLogger(__name__).info("Application build: %s", build_info)

    html_path = RESOURCE_ROOT / "web" / "index.html"
    url = html_path.resolve().as_uri()
    api = Api()
    api._window = webview.create_window(
        f"{APP_NAME} v{build_info['application_version']}",
        url,
        width=900,
        height=700,
        min_size=(520, 480),
        js_api=api,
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
