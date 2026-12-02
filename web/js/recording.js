/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

(() => {
  const byId = id => document.getElementById(id);
  const button = byId('recordButton');
  const status = byId('recordStatus');
  const elapsed = byId('recordElapsed');
  const diagnostic = byId('diagnosticMode');
  const preferences = byId('recordSettings');
  const format = byId('recordFormat');
  const api = () => window.pywebview.api;
  let state = null;
  let pending = false;
  let diagnosticPending = false;
  let version = 0;

  function render() {
    if (!state) return;
    const {recording, converting, record_elapsed_seconds} = state;
    button.disabled = pending || converting || diagnosticPending;
    if (!diagnosticPending) diagnostic.checked = !!state.diagnostic_mode;
    diagnostic.disabled = pending || diagnosticPending || recording || converting || !!state.transcribing;
    const label = recording ? '録音停止' : '録音開始';
    if (button.textContent !== label) button.textContent = label;
    button.classList.toggle('recording', recording);
    status.classList.toggle('recording', recording);
    const message = recording
      ? pending ? '録音を保存中' : '録音中'
      : pending ? '録音を準備中' : converting ? 'MP3 変換中' : '録音停止中';
    if (status.textContent !== message) status.textContent = message;
    const seconds = Math.floor(record_elapsed_seconds || 0);
    elapsed.textContent = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
      .map(value => String(value).padStart(2, '0')).join(':');
  }

  button.addEventListener('click', async () => {
    if (button.disabled || !state) return;
    const stopping = state.recording;
    pending = true;
    version++;
    render();
    try {
      let response;
      if (stopping) {
        response = await api().stop_record();
      } else {
        const dialog = await api().open_save_file_dialog();
        if (dialog?.error) throw Error(dialog.error);
        if (!dialog?.path) return;
        response = await api().start_record(dialog.path);
      }
      if (!response?.ok) throw Error(response?.error || '不明なエラー');
      state = {
        ...state,
        recording: !stopping,
        converting: !!response.converting,
        record_elapsed_seconds: response.record_elapsed_seconds ?? 0,
      };
      if (response.warning) window.showToast?.('録音に欠落があります: ' + response.warning, 'error');
      if (stopping && !response.converting) window.showToast?.('録音を保存しました。', 'success');
    } catch (error) {
      const action = stopping ? '録音停止' : '録音開始';
      window.showToast?.(action + 'に失敗しました: ' + error.message, 'error');
    } finally {
      pending = false;
      version++;
      render();
    }
  });

  diagnostic.addEventListener('change', async () => {
    const enabled = diagnostic.checked;
    diagnosticPending = true;
    version++;
    render();
    try {
      const response = await api().transcription('set_diagnostic_mode', {enabled});
      if (response.error) throw Error(response.error);
      state.diagnostic_mode = response.diagnostic_mode;
    } catch (error) {
      window.showToast?.(error.message, 'error');
    } finally {
      diagnosticPending = false;
      version++;
      render();
    }
  });

  async function refreshPreferences(action = 'status', value = null) {
    if (!window.pywebview?.api?.recording_preferences) return;
    preferences.disabled = true;
    const resetDirectory = byId('recordDirectoryReset');
    try {
      const data = await api().recording_preferences(action, value);
      if (data.error) throw Error(data.error);
      format.value = data.format;
      byId('recordDirectoryPath').textContent = data.directory || '既定のフォルダー';
      resetDirectory.disabled = !data.directory;
    } catch (error) {
      window.showToast?.('録音設定を取得できませんでした: ' + error.message, 'error');
    } finally {
      preferences.disabled = false;
    }
  }

  format.addEventListener('change', () => refreshPreferences('format', format.value));
  byId('recordDirectory').addEventListener('click', () => refreshPreferences('choose_directory'));
  byId('recordDirectoryReset').addEventListener('click', () => refreshPreferences('reset_directory'));
  if (window.pywebview?.api?.recording_preferences) refreshPreferences();
  else window.addEventListener('pywebviewready', () => refreshPreferences(), {once: true});

  window.recording = {
    version: () => version,
    update(data, requestedVersion) {
      if (pending || diagnosticPending || requestedVersion !== version) return;
      state = data;
      render();
    },
    refreshPreferences,
  };
})();
