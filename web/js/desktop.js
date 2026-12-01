/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

(() => {
  const byId = id => document.getElementById(id);
  const actions = {
    bypass: 'マイク音声処理', mute: 'モニターのミュート', record: '録音',
    transcription: '文字起こし', window: 'ウィンドウの表示',
  };
  const inputs = {};
  for (const [action, name] of Object.entries(actions)) {
    const label = document.createElement('label');
    const field = document.createElement('input');
    const error = document.createElement('small');
    field.type = 'text';
    field.maxLength = 48;
    field.autocomplete = 'off';
    field.spellcheck = false;
    label.append(name, field, error);
    byId('hotkeyFields').append(label);
    inputs[action] = {field, error};
  }

  let initialized = false;
  let polling = false;
  let localError = '';
  const call = (action, data) => window.pywebview.api.desktop(action, data);

  function display(id, value) {
    const target = byId(id);
    if (target.textContent !== value) target.textContent = value;
    target.hidden = !value;
  }

  async function update() {
    if (polling) return;
    polling = true;
    try {
      const data = await call('status');
      if (data.error) throw Error(data.error);
      if (!initialized) {
        initialized = true;
        byId('desktopFields').disabled = !data.supported;
        byId('closeToTray').checked = !!data.close_to_tray;
        for (const [action, {field}] of Object.entries(inputs)) {
          field.value = data.shortcuts?.[action] || '';
        }
        byId('monitorMute').hidden = false;
      }
      for (const [action, {error}] of Object.entries(inputs)) {
        error.textContent = data.hotkey_errors?.[action] || '';
      }
      display('desktopError', localError || data.desktop_error ||
        (!data.supported ? '通知領域とグローバルホットキーは Windows に対応しています。' : ''));
      const states = [
        data.running && 'バイパス中', data.muted && 'モニター消音',
        data.recording && '録音中', data.converting && 'MP3 変換中',
        data.transcribing && !byId('settingsView').hidden && '文字起こし中',
      ];
      display('activitySummary', states.filter(Boolean).join(' · '));
      byId('activityBar').hidden = !states.some(Boolean);
      byId('quickRecord').hidden = !data.recording || !byId('audioView').hidden && !byId('settingsView').hidden;
      byId('quickBypass').hidden = !data.running || !byId('audioView').hidden && !byId('settingsView').hidden;
      if (data.voice) window.renderVoiceStatus(data.voice);
      display('audioRuntimeError', [data.stream_error, data.record_error, data.voice?.error].filter(Boolean).join(' / '));
      byId('monitorMute').setAttribute('aria-pressed', String(data.muted));
      byId('startBtn').disabled = data.running;
      byId('stopBtn').disabled = !data.running;
      byId('recBtn').disabled = data.recording || data.converting;
      byId('recBtn').classList.toggle('recording', data.recording);
      byId('recStopBtn').disabled = !data.recording;
      byId('bypassStatus').textContent = data.running ? 'バイパス中' : 'バイパス停止中';
      byId('recordStatus').textContent = data.recording ? '録音中' : data.converting ? 'MP3 変換中' : '録音停止中';
      if (byId('audioDiagnostics').open) {
        const stats = await window.pywebview.api.get_audio_diagnostics();
        display('diagnosticTimes', `処理 ${stats.callbacks} 回 · 中央値 ${stats.median_ms.toFixed(2)} ms · 99%点 ${stats.p99_ms.toFixed(2)} ms · 最大 ${stats.max_ms.toFixed(2)} ms · 締切超過 ${stats.over_deadline} 回${stats.voice?.active ? ` · ${stats.voice.engine} ${stats.voice.latency_samples} サンプル遅延 · 直近 ${stats.voice.processing_ms.toFixed(2)} ms` : ''}`);
        display('diagnosticBuffers', `入力不足 ${stats.input_underflow} / 超過 ${stats.input_overflow} · 出力不足 ${stats.output_underflow} / 超過 ${stats.output_overflow}`);
      }
    } catch (error) {
      display('desktopError', error.message);
    } finally {
      polling = false;
    }
  }

  byId('desktopForm').addEventListener('submit', async event => {
    event.preventDefault();
    byId('desktopFields').disabled = true;
    try {
      const response = await call('configure', {
        close_to_tray: byId('closeToTray').checked,
        shortcuts: Object.fromEntries(Object.entries(inputs).map(([action, {field}]) => [action, field.value.trim()])),
      });
      if (response.error) throw Error(response.error);
      localError = '';
      window.showToast?.('デスクトップ設定を保存しました。', 'success');
    } catch (error) {
      localError = error.message;
    } finally {
      byId('desktopFields').disabled = false;
      update();
    }
  });
  byId('monitorMute').addEventListener('click', async () => {
    const response = await call('mute');
    if (response.error) window.showToast?.(response.error, 'error');
    update();
  });
  byId('refreshDevices').addEventListener('click', () => window.loadAudioDevices(true));

  function start() {
    if (!window.pywebview?.api?.desktop) return;
    update();
    setInterval(update, 600);
  }
  if (window.pywebview?.api?.desktop) start();
  else window.addEventListener('pywebviewready', start, {once: true});
})();
