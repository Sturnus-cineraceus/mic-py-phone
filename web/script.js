/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

const element = id => document.getElementById(id);
let settingsPane = 'recognitionView';

function showSettings(pane = settingsPane) {
  settingsPane = pane;
  for (const button of document.querySelectorAll('[data-pane]')) {
    const selected = button.dataset.pane === pane;
    element(button.dataset.pane).hidden = !selected;
    button.setAttribute('aria-pressed', String(selected));
  }
  element('settingsView').hidden = false;
  element('transcriptView').hidden = true;
  element('settingsButton').hidden = true;
  element('transcriptViewButton').hidden = false;
  element('location').textContent = '設定';
  element(pane + 'Button').focus();
}

function closeSettings() {
  element('settingsView').hidden = true;
  element('transcriptView').hidden = false;
  element('settingsButton').hidden = false;
  element('transcriptViewButton').hidden = true;
  element('location').textContent = '文字起こし';
  element('settingsButton').focus();
}

for (const button of document.querySelectorAll('[data-pane]')) {
  button.addEventListener('click', () => showSettings(button.dataset.pane));
}
element('settingsButton').addEventListener('click', () => showSettings());
element('manageModels').addEventListener('click', () => showSettings('asrModels'));
element('transcriptViewButton').addEventListener('click', closeSettings);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !element('settingsView').hidden) closeSettings();
});

for (const [id, action] of Object.entries({
  startBtn: startBypass, stopBtn: stopBypass, quickBypass: stopBypass,
  recBtn: startRecording, recStopBtn: stopRecording, quickRecord: stopRecording,
  saveBtn: saveSettings, loadBtn: loadSettings, resetBtn: resetSettings,
})) element(id).addEventListener('click', action);

async function loadBuildInfo() {
  try {
    const info = await window.pywebview.api.get_build_info();
    const dev = info.build_type === 'development' ? ` (dev${info.git_commit ? ', ' + info.git_commit.slice(0, 7) : ''})` : '';
    element('appVersion').textContent = `Live Subtitle Generator v${info.application_version}${dev}`;
    element('buildInfo').textContent = JSON.stringify(info, null, 2);
  } catch (error) {
    element('appVersion').textContent = 'バージョン情報を取得できません';
  }
}
if (window.pywebview && window.pywebview.api) loadBuildInfo();
else window.addEventListener('pywebviewready', loadBuildInfo, {once: true});
