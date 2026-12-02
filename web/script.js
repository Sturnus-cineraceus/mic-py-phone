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
for (const id of ['manageModels', 'asrManageModels']) {
  element(id).addEventListener('click', () => showSettings('asrModels'));
}
element('transcriptViewButton').addEventListener('click', closeSettings);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !element('settingsView').hidden && !element('aboutDialog').open) closeSettings();
});

for (const [id, action] of Object.entries({
  startBtn: startBypass, stopBtn: stopBypass, quickBypass: stopBypass,
  saveBtn: saveSettings, loadBtn: loadSettings, resetBtn: resetSettings,
})) element(id).addEventListener('click', action);
