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
        playwright.expect(page.get_by_role("button", name="録音停止")).to_have_count(0)
        page.evaluate("state.running = true")
        page.locator("#transcriptViewButton").click()
        playwright.expect(page.locator("#recordStatus")).to_have_text("録音中")
        page.get_by_role("button", name="録音停止").click()
        page.locator("#quickBypass").click()
        playwright.expect(page.locator("#activityBar")).to_be_hidden()
        browser.close()


def test_recording_controls_on_main_screen():
    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as session:
        browser = session.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 416, "height": 350})
        page.add_init_script("""
          window.activity = {recording: false, converting: false};
          window.starts = [];
          window.asrCommands = [];
          let preferences = {format: 'wav', directory: ''};
          window.pywebview = {api: {
            async desktop() { return {...activity}; },
            async transcription(action, data) {
              if (action !== 'status') asrCommands.push(action);
              if (action === 'set_diagnostic_mode') {
                activity.diagnostic_mode = data.enabled;
                return {diagnostic_mode: activity.diagnostic_mode};
              }
              return {active: false, models: [], download: {}};
            },
            async open_save_file_dialog() {
              return new Promise(resolve => { window.selectRecording = resolve; });
            },
            async start_record(path) {
              starts.push(path);
              if (starts.length === 1) return {error: '入力マイクを使用できません'};
              Object.assign(activity, {recording: true, record_elapsed_seconds: 0});
              return {ok: true};
            },
            async stop_record() {
              return new Promise(resolve => {
                window.finishRecording = () => {
                  Object.assign(activity, {recording: false, converting: true});
                  resolve({ok: true, converting: true, record_elapsed_seconds: 65});
                };
              });
            },
          }};
          window.connectPreferences = () => {
            window.pywebview.api.recording_preferences = async (action, value) => {
              if (!['status', 'format', 'choose_directory', 'reset_directory'].includes(action)) {
                return {error: '未対応の操作です'};
              }
              if (action === 'format') preferences.format = value;
              if (action === 'choose_directory') preferences.directory = 'C:/recordings';
              if (action === 'reset_directory') preferences.directory = '';
              return preferences;
            };
            window.dispatchEvent(new Event('pywebviewready'));
          };
        """)
        page.goto((Path(__file__).resolve().parents[1] / "web/index.html").as_uri())
        button = page.locator("#recordButton")
        status = page.locator("#recordStatus")
        elapsed = page.get_by_role("timer", name="録音経過時間")
        diagnostic = page.get_by_role("checkbox", name="診断モード")
        playwright.expect(button).to_have_text("録音開始")
        playwright.expect(button).to_be_enabled()
        playwright.expect(elapsed).to_have_text("00:00:00")
        playwright.expect(diagnostic).not_to_be_checked()
        for width, height in ((900, 700), (520, 480), (416, 350)):
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("""() => {
              const record = document.querySelector('#recordButton').getBoundingClientRect();
              const layout = document.querySelector('.diagnostic-mode').getBoundingClientRect();
              const source = document.querySelector('#asrConfiguration').getBoundingClientRect();
              return record.left >= 0 && record.bottom <= source.top &&
                layout.left > record.right && layout.right <= innerWidth &&
                layout.top < record.bottom && layout.bottom > record.top;
            }""")

        button.click()
        playwright.expect(button).to_be_disabled()
        playwright.expect(status).to_have_text("録音を準備中")
        page.evaluate("selectRecording({path: null})")
        playwright.expect(button).to_be_enabled()
        assert page.evaluate("starts.length") == 0
        button.click()
        page.evaluate("selectRecording({path: 'sample.mp3'})")
        playwright.expect(
            page.get_by_text("入力マイクを使用できません", exact=False)
        ).to_be_visible()
        playwright.expect(button).to_be_enabled()

        button.click()
        page.evaluate("selectRecording({path: 'sample.mp3'})")
        playwright.expect(button).to_have_text("録音停止")
        playwright.expect(status).to_have_text("録音中")
        playwright.expect(status).to_have_class("recording")
        playwright.expect(diagnostic).to_be_disabled()
        page.evaluate("activity.record_elapsed_seconds = 65")
        playwright.expect(elapsed).to_have_text("00:01:05")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        assert page.evaluate("asrCommands") == []

        button.click()
        playwright.expect(button).to_be_disabled()
        playwright.expect(status).to_have_text("録音を保存中")
        page.evaluate("finishRecording()")
        playwright.expect(status).to_have_text("MP3 変換中")
        playwright.expect(button).to_be_disabled()
        playwright.expect(elapsed).to_have_text("00:01:05")
        page.evaluate("activity.converting = false")
        playwright.expect(button).to_be_enabled()

        diagnostic.check()
        playwright.expect(diagnostic).to_be_checked()
        assert page.evaluate("asrCommands") == ["set_diagnostic_mode"]
        page.evaluate("activity.transcribing = true")
        playwright.expect(diagnostic).to_be_disabled()
        page.evaluate(
            "Object.assign(activity, {transcribing: false, diagnostic_mode: false})"
        )
        playwright.expect(diagnostic).not_to_be_checked()
        playwright.expect(diagnostic).to_be_enabled()

        page.locator("#settingsButton").click()
        page.locator("#audioViewButton").click()
        playwright.expect(button).to_be_hidden()
        playwright.expect(page.get_by_label("入力マイク")).to_be_visible()
        playwright.expect(page.get_by_label("録音形式")).to_be_disabled()
        page.evaluate("connectPreferences()")
        playwright.expect(page.locator("#recordDirectoryPath")).to_have_text(
            "既定のフォルダー"
        )
        page.get_by_label("録音形式").select_option("mp3")
        page.get_by_role("button", name="保存先を選択…").click()
        playwright.expect(page.locator("#recordDirectoryPath")).to_have_text(
            "C:/recordings"
        )
        page.get_by_role("button", name="既定に戻す", exact=True).click()
        playwright.expect(page.locator("#recordDirectoryPath")).to_have_text(
            "既定のフォルダー"
        )
        browser.close()
