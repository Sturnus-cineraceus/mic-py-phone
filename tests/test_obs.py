# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from http.client import HTTPConnection
from contextlib import contextmanager
from urllib.parse import urlsplit

import numpy as np
import pytest

from pymic.audio.sources import AudioFrame, MicrophoneSource
from pymic.obs import Subtitles


@contextmanager
def local_get(url, timeout=3):
    address = urlsplit(url)
    conn = HTTPConnection(address.hostname, address.port, timeout=timeout)
    try:
        conn.request("GET", address.path)
        response = conn.getresponse()
        assert response.status == 200
        yield response
    finally:
        conn.close()


def test_shared_capture_keeps_output_independent():
    bypass = Mock(stream=Mock(active=True))
    attached = threading.Event()
    busy = threading.Event()
    release = threading.Event()
    received = []

    def attach(listener):
        bypass.listener = listener
        attached.set()

    bypass.attach_source = attach

    def recognize(frame):
        busy.set()
        release.wait(3)
        received.append(frame)

    source = MicrophoneSource(1, bypass)
    samples = np.ones((32, 1), np.float32)
    completed = threading.Event()
    for _ in range(2):
        attached.clear()
        busy.clear()
        release.clear()
        completed.clear()
        received.clear()
        source.start(recognize, lambda *_: completed.set())
        try:
            assert attached.wait(2)
            for i in range(100):
                bypass.listener(AudioFrame(samples, 48000, i * 32, raw=samples))
                if i == 0:
                    assert busy.wait(2)
            release.set()
            bypass.stream.active = False
            assert completed.wait(2)
            assert 1 <= len(received) <= 9
            assert not np.shares_memory(received[0].raw, samples)
        finally:
            release.set()
            source.stop()
            bypass.stream.active = True
        assert not source.alive
    assert bypass.detach_source.call_count == 2


def test_stream_snapshots_and_lifecycle(tmp_path):
    path = tmp_path / "obs.json"
    service = Subtitles(path, 0)

    def event(response):
        while line := response.readline():
            if line.startswith(b"data: "):
                return json.loads(line[6:])
        pytest.fail("unexpected end of stream")

    try:
        service.configure(True, {})
        url = service.status()["url"]
        events = url.replace("/subtitle", "/events")
        with local_get(url, timeout=3) as page:
            assert b"subtitle.js" in page.read()
        with (
            local_get(events, timeout=3) as first,
            local_get(events, timeout=3) as second,
        ):
            assert event(first)["text"] == event(second)["text"] == ""
            service.publish("first")
            assert event(first)["text"] == event(second)["text"] == "first"
            service.publish("<b>second</b>")
            assert event(first)["text"] == "<b>second</b>"
            service.configure(True, {"size": 64})
            assert event(first)["style"]["size"] == 64
        with local_get(events, timeout=3) as reconnect:
            assert event(reconnect)["text"] == "<b>second</b>"
            service.publish("")
            assert event(reconnect)["text"] == ""
        conflict = Subtitles(tmp_path / "other.json", service.server.server_port)
        with pytest.raises(OSError, match="字幕配信のポート"):
            conflict.configure(True, {})
        service.close()
        service.configure(True, service.style)
        assert service.snapshot()["text"] == ""
        assert json.loads(path.read_text())["enabled"]
    finally:
        service.close()

    restored = Subtitles(path, 0)
    try:
        assert restored.status()["enabled"]
        assert restored.style["size"] == 64
    finally:
        restored.close()


def test_saved_audio_routing(monkeypatch, tmp_path):
    from pymic.api import Api
    from pymic.config.settings import SettingsManager

    settings = SettingsManager()
    settings._settings_path = tmp_path / "settings.json"
    monkeypatch.setattr("pymic.api.SettingsManager", lambda: settings)
    start = Mock(return_value={"running": True})
    monkeypatch.setattr("pymic.audio.bypass.BypassController.start", start)
    api = Api()
    try:
        start.assert_not_called()
        api.selected_input, api.selected_output = 10, 11
        monkeypatch.setattr(api, "is_running", lambda: {"running": True})
        assert api.save_settings()["ok"]
    finally:
        api._close()
    restored = Api()
    try:
        start.assert_called_once_with(10, 11)
        assert restored.save_settings()["ok"]
        assert not settings.load()["bypass_enabled"]
    finally:
        restored._close()


def test_stop_blocks_late_subtitles():
    from pymic.session.transcription import TranscriptionSession

    session = TranscriptionSession()
    session.thread = Mock()
    session.source = Mock()
    captions = []
    session.on_subtitle = captions.append
    session._append(SimpleNamespace(text="first"))
    session.stop()
    session._append(SimpleNamespace(text="late"))
    assert captions == ["first", ""]
    assert len(session._results) == 2


def test_overlay_browser(tmp_path):
    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    from playwright.sync_api import sync_playwright, expect

    service = Subtitles(tmp_path / "obs.json", 0)
    try:
        service.configure(True, {"duration": 1})
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=executable)
            page = browser.new_page()
            page.goto(service.status()["url"])
            caption = page.locator("#caption")
            expect(caption).to_be_empty()
            service.publish("<em>字幕</em>")
            expect(caption).to_have_text("<em>字幕</em>")
            assert caption.locator("*").count() == 0
            expect(caption).to_be_empty(timeout=3500)
            page.reload()
            expect(caption).to_be_empty()
            browser.close()
    finally:
        service.close()


def test_subtitle_controls(tmp_path, monkeypatch):
    from pymic.api import Api

    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    from playwright.sync_api import sync_playwright, expect

    path = tmp_path / "obs.json"
    path.write_text(
        json.dumps({"enabled": False, "style": {"size": 56}}), encoding="utf-8"
    )
    service = Subtitles(path, 0)
    api = SimpleNamespace(
        _subtitles=service,
        _transcription=SimpleNamespace(lock=threading.Lock(), closed=False),
    )
    opened = Mock(return_value=True)
    monkeypatch.setattr("webbrowser.open", opened)

    def deny(*args):
        raise OSError("テスト用のエラー")

    def obs(action, data, failure):
        with monkeypatch.context() as patch:
            if failure == "start":
                patch.setattr("pymic.obs.LocalServer", deny)
            if failure == "save":
                patch.setattr("pymic.obs.write_json_atomic", deny)
            return Api.obs(api, action, data)

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=executable)
            page = browser.new_page(viewport={"width": 900, "height": 700})
            page.expose_function("subtitleApi", obs)
            page.add_init_script("""
              window.pywebview = {api: {
                async obs(action, data) {
                  const result = await subtitleApi(action, data, window.failure);
                  if (action === 'configure' && window.failure === 'response') {
                    throw new Error('bridge');
                  }
                  return result;
                },
              }};
            """)
            page.goto((Path(__file__).resolve().parents[1] / "web/index.html").as_uri())
            toggle = page.locator("#obsQuick")
            expect(toggle).to_have_text("字幕配信 OFF")
            for width, height in ((900, 700), (520, 480)):
                page.set_viewport_size({"width": width, "height": height})
                assert (
                    toggle.bounding_box()["y"]
                    == page.locator("#voiceQuick").bounding_box()["y"]
                )
                expect(page.locator("#asrSave")).to_be_in_viewport()
                assert page.locator(".result-area").bounding_box()["height"] >= 100

            page.evaluate("window.failure = 'start'")
            toggle.click()
            expect(page.locator("#toastArea")).to_contain_text("字幕配信のポート")
            expect(toggle).to_have_attribute("aria-pressed", "false")
            assert not service.status()["enabled"]

            page.evaluate("window.failure = null")
            toggle.click()
            expect(toggle).to_have_text("字幕配信 ON")
            assert json.loads(path.read_text(encoding="utf-8"))["enabled"]
            url = service.status()["url"]
            overlay = browser.new_page()
            overlay.goto(url)
            service.publish("字幕の表示")
            caption = overlay.locator("#caption")
            expect(caption).to_have_text("字幕の表示")
            expect(caption).to_have_css("font-size", "56px")

            page.locator("#settingsButton").click()
            page.get_by_role("button", name="字幕配信", exact=True).click()
            expect(page.locator("#obsView").get_by_role("checkbox")).to_have_count(0)
            expect(page.get_by_label("ブラウザソースURL")).to_have_value(url)
            page.get_by_role("button", name="ブラウザで開く").click()
            expect(page.locator("#obsStatus")).to_have_text("字幕配信中")
            opened.assert_called_once_with(url)
            page.get_by_text("字幕スタイル", exact=True).click()
            page.get_by_label("文字サイズ (px)").fill("64")
            page.get_by_label("文字サイズ (px)").press("Tab")
            expect(caption).to_have_css("font-size", "64px")
            assert service.status()["url"] == url
            overlay.close()

            page.locator("#transcriptViewButton").click()
            page.evaluate("window.failure = 'save'")
            toggle.click()
            expect(toggle).to_have_text("字幕配信 OFF")
            expect(page.locator("#toastArea")).to_contain_text("テスト用のエラー")
            assert not service.status()["enabled"]

            page.evaluate("window.failure = 'response'")
            toggle.click()
            expect(toggle).to_have_text("字幕配信 ON")
            expect(page.locator("#toastArea")).to_contain_text(
                "字幕配信の操作結果を確認できませんでした"
            )
            assert service.status()["enabled"]
            page.evaluate("window.failure = null")
            toggle.click()
            expect(toggle).to_have_text("字幕配信 OFF")
            assert not json.loads(path.read_text(encoding="utf-8"))["enabled"]
            browser.close()
    finally:
        service.close()
