# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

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
        page = browser.new_page(viewport={"width": 900, "height": 700})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("""
          let active = false;
          let wav = null;
          let ready = false;
          window.completeDownload = () => {
            ready = true;
            download = {...download, state: 'complete', received: download.total};
          };
          window.many = () => { result = Array.from({length: 205}, (_, index) =>
            ({id:index+2, start:index, end:index+1, text:'長時間の文字起こし結果'})); };

          let result = [];
          let download = {state: 'idle'};
          window.calls = [];
          window.failNext = '';
          window.pywebview = {api: {async transcription(action, data) {
            calls.push([action, data]);
            if (action === window.failNext) {
              window.failNext = '';
              return {error: '認識を開始できませんでした'};
            }
            if (action === 'choose_wav') wav = 'C:/sample.wav';
            if (action === 'start') {
              active = true;
              result = [{id: 1, start: 1.2, end: 2.5, text: '<音声>', final: true}];
            }
            if (action === 'stop' || action === 'cancel') active = false;
            if (action === 'clear') result = [];
            if (action === 'download') download = {state: 'downloading',
                model: data.model, received: 15, total: 100};
            if (action === 'cancel_download') download.state = 'cancelled';
            if (action === 'status') return {active, wav, dependency: true,
                model: 'small', language: 'ja', device: 'cpu',
                model_error: ready ? null : 'Whisper small が導入されていません。',
                state: active ? 'listening' : 'idle',
                root: 'C:/models', minimum: 1, download,
                models: [{id: 'small', size: 486212372, ready, installed: ready}],
                segments: result.filter(segment => segment.id > data.after)};
            return {ok: true};
          }}};
        """)
        page.goto((Path(__file__).resolve().parents[1] / "web/index.html").as_uri())
        playwright.expect(page.locator("#transcriptView")).to_be_visible()
        playwright.expect(page.locator("#settingsView")).to_be_hidden()
        playwright.expect(page.locator("#asrEnabled")).to_be_disabled()
        page.locator("#manageModels").click()
        playwright.expect(page.locator("#asrCatalog")).to_be_visible()
        playwright.expect(
            page.get_by_role("button", name="Whisper small を使用する")
        ).to_be_disabled()
        page.get_by_role("button", name="Whisper small ダウンロード").click()
        playwright.expect(page.locator("#asrProgress")).to_have_js_property("value", 15)
        page.locator("#asrDownloadCancel").click()
        page.get_by_role("button", name="Whisper small 再試行").click()
        playwright.expect(page.locator("#asrProgress")).to_have_js_property("value", 15)
        page.locator("#transcriptViewButton").click()
        playwright.expect(page.locator("#guideText")).to_contain_text(
            "導入されていません"
        )
        playwright.expect(page.locator("#asrEnabled")).to_be_disabled()
        page.evaluate("completeDownload()")
        playwright.expect(page.locator("#modelGuide")).to_be_hidden()
        playwright.expect(page.locator("#asrEnabled")).to_be_enabled()
        playwright.expect(page.locator("#modelSummary")).to_contain_text(
            "Whisper small"
        )
        playwright.expect(page.locator("#audioView")).to_be_hidden()
        playwright.expect(page.locator("#asrEnabled")).to_have_text("開始")
        assert page.locator("#asrLanguage").input_value() == "ja"
        page.locator("#asrSource").select_option("wav")
        page.locator("#asrChooseWav").click()
        playwright.expect(page.locator("#asrWavPath")).to_have_text("sample.wav")
        page.evaluate("window.failNext = 'start'")
        page.locator("#asrEnabled").click()
        playwright.expect(page.locator("#asrError")).to_have_text(
            "認識を開始できませんでした"
        )
        page.locator("#asrEnabled").click()
        assert (
            page.evaluate("calls.find(([action]) => action === 'start')[1].source")
            == "wav"
        )
        playwright.expect(page.locator("#asrResults li")).to_contain_text("<音声>")
        playwright.expect(page.locator("#asrResults time")).to_have_text(
            "00:00:01.200 – 00:00:02.500"
        )
        playwright.expect(page.locator("#asrSource")).to_be_disabled()
        page.locator("#asrEnabled").click()
        page.evaluate("many()")
        playwright.expect(page.locator("#asrResults li")).to_have_count(200)
        heights = []
        for width, height in [(900, 700), (520, 480), (416, 350)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("""() => {
                const list = document.getElementById('asrResults');
                const root = document.documentElement;
                return root.scrollHeight === innerHeight && root.scrollWidth === innerWidth
                  && list.scrollHeight > list.clientHeight && list.clientHeight > 0
                  && ['asrEnabled','asrCancel','asrSave','asrFormat','asrCopy','asrClear']
                    .every(id => {const r=document.getElementById(id).getBoundingClientRect();
                      return r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth});
            }""")
            heights.append(page.locator("#asrResults").bounding_box()["height"])
        assert heights[0] > heights[1] > heights[2]
        for fmt in ["TXT", "SRT", "JSON"]:
            page.locator("#asrFormat").select_option(fmt)
            page.locator("#asrSave").click()
            assert (
                page.evaluate("calls.filter(([a]) => a === 'export').at(-1)[1].format")
                == fmt.lower()
            )
        page.locator("#asrSource").select_option("mic")
        page.locator("#asrEnabled").click()
        page.locator("#asrCancel").click()
        assert page.evaluate("calls.some(([action]) => action === 'cancel')")
        page.locator("#asrClear").click()
        playwright.expect(page.locator("#asrResults")).to_be_hidden()
        page.locator("#settingsButton").click()
        playwright.expect(page.locator("#asrCatalog")).to_contain_text("選択中")
        assert page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        assert not errors
        browser.close()
