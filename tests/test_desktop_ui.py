# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Browser UI test using an isolated mock of the Python bridge."""

import os
from pathlib import Path

import pytest


def test_desktop_settings_and_shared_activity():
    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as session:
        browser = session.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 520, "height": 590})
        page.add_init_script("""
          const shortcuts = {bypass: '', record: '', mute: '', transcription: '', window: ''};
          window.state = {supported: true, close_to_tray: false, shortcuts, hotkey_errors: {}};
          window.pywebview = {api: {
            async voice(patch) {
              state.voice = Object.assign({enabled: false, pitch: 0, formant: 0, wet: 100},
                state.voice, patch);
              return state.voice;
            },
            async stop_record() { state.recording = false; return {ok: true}; },
            async stop_bypass() { state.running = false; return {ok: true}; },
            async desktop(action, data) {
              if (action === 'configure') {
                window.saved = data;
                Object.assign(state, data, {hotkey_errors: {mute: '他のアプリが使用しています'}});
                return {ok: true};
              }
              return state;
            },
            async transcription() { return {models: [], download: {}, root: 'models'}; },
          }};
        """)
        page.goto((Path(__file__).resolve().parents[1] / "web/index.html").as_uri())
        page.locator("#voiceQuick").click()
        playwright.expect(page.locator("#voiceQuick")).to_contain_text("出力待機")
        page.locator("#settingsButton").click()
        page.locator("#audioViewButton").click()
        page.get_by_text("ボイスチェンジャー", exact=True).click()
        playwright.expect(page.locator("#voiceEnabled")).to_be_checked()
        page.locator("#voicePreset").select_option("4,15")
        playwright.expect(page.locator("#pitch")).to_have_value("4")
        page.locator("#voiceReset").click()
        playwright.expect(page.locator("#voiceQuick")).to_have_attribute(
            "aria-pressed", "false"
        )
        playwright.expect(page.locator("#formant")).to_have_value("0")
        page.locator("#desktopViewButton").click()
        playwright.expect(page.locator("#audioView")).to_be_hidden()
        page.locator("#closeToTray").check()
        page.get_by_label("モニターのミュート").fill("Ctrl+Alt+M")
        page.get_by_role("button", name="デスクトップ設定を保存").click()
        playwright.expect(
            page.get_by_text("他のアプリが使用しています")
        ).to_be_visible()
        assert page.evaluate(
            "saved.close_to_tray && saved.shortcuts.mute === 'Ctrl+Alt+M'"
        )
        page.evaluate("Object.assign(state, {recording: true, transcribing: true})")
        playwright.expect(page.locator("#activitySummary")).to_contain_text("録音中")
        playwright.expect(page.locator("#activitySummary")).to_contain_text(
            "文字起こし中"
        )
        assert page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        page.locator("#audioViewButton").click()
        playwright.expect(page.locator("#recordStatus")).to_have_text("録音中")
        page.evaluate("state.running = true")
        page.locator("#transcriptViewButton").click()
        page.locator("#quickRecord").click()
        page.locator("#quickBypass").click()
        playwright.expect(page.locator("#activityBar")).to_be_hidden()
        browser.close()
