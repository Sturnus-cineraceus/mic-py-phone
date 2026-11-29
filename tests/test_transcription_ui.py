"""Independent UI exercise. Set PYMIC_TEST_BROWSER to a Chromium executable."""

import os
from pathlib import Path

import pytest


def test_transcription_browser_controls():
    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as session:
        browser = session.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 520, "height": 625})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("""
          let active = false;
          let wav = null;
          let result = [];
          let download = {state: 'idle'};
          window.calls = [];
          window.pywebview = {api: {async transcription(action, data) {
            calls.push([action, data]);
            if (action === 'choose_wav') wav = 'C:/sample.wav';
            if (action === 'start') {
              active = true;
              result = [{id: 1, start: 1.2, end: 2.5, text: '<音声>', final: true}];
            }
            if (action === 'stop') active = false;
            if (action === 'clear') result = [];
            if (action === 'download') download = {state: 'downloading',
                model: data.model, received: 15, total: 100};
            if (action === 'cancel_download') download.state = 'cancelled';
            if (action === 'status') return {active, wav, dependency: true,
                model: 'small', language: 'ja', device: 'cpu',
                state: active ? 'listening' : 'idle',
                root: 'C:/models', minimum: 1, download,
                models: [{id: 'small', size: 486212372, ready: false, installed: false}],
                segments: result.filter(segment => segment.id > data.after)};
            return {ok: true};
          }}};
        """)
        page.goto((Path(__file__).resolve().parents[1] / "web/index.html").as_uri())
        page.locator("#transcriptViewButton").click()
        playwright.expect(page.locator("#audioView")).to_be_hidden()
        playwright.expect(page.locator("#asrEnabled")).not_to_be_checked()
        assert page.locator("#asrLanguage").input_value() == "ja"
        page.locator("#asrSource").select_option("wav")
        page.locator("#asrChooseWav").click()
        playwright.expect(page.locator("#asrWavPath")).to_have_text("C:/sample.wav")
        page.locator("#asrEnabled").check()
        assert (
            page.evaluate("calls.find(([action]) => action === 'start')[1].source")
            == "wav"
        )
        playwright.expect(page.locator("#asrResults li")).to_contain_text("<音声>")
        playwright.expect(page.locator("#asrResults time")).to_have_text(
            "00:00:01.200 – 00:00:02.500"
        )
        playwright.expect(page.locator("#asrSource")).to_be_disabled()
        page.locator("#asrEnabled").uncheck()
        page.locator("#asrFormat").select_option("SRT")
        page.locator("#asrSave").click()
        assert (
            page.evaluate("calls.find(([action]) => action === 'export')[1].format")
            == "srt"
        )
        page.locator("#asrClear").click()
        playwright.expect(page.locator("#asrResults")).to_be_hidden()
        page.locator("#asrModels summary").click()
        page.get_by_role("button", name="Whisper small ダウンロード").click()
        playwright.expect(page.locator("#asrProgress")).to_have_js_property("value", 15)
        page.locator("#asrDownloadCancel").click()
        playwright.expect(
            page.get_by_role("button", name="Whisper small 再試行")
        ).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        assert not errors
        browser.close()
