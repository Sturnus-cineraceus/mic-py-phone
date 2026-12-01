/* Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later */
(() => {
  const field = id => document.getElementById(id);
  const parameters = ['pitch', 'formant', 'wet'];
  let busy = false;
  let pending = null;
  let previousError = '';

  function showValue(key, value) {
    field(key).value = value;
    field(key).nextElementSibling.textContent = value + (key === 'pitch' ? ' 半音' : '%');
  }

  function render(state) {
    field('voiceFields').disabled = field('voiceQuick').disabled = false;
    field('voiceEnabled').checked = state.enabled;
    field('voiceQuick').setAttribute('aria-pressed', String(state.enabled));
    field('voiceQuick').textContent = 'ボイスチェンジャー ' +
      (state.active ? 'ON' : state.enabled ? 'ON（出力待機）' : 'OFF');
    for (const key of parameters) showValue(key, state[key]);
    const pair = [state.pitch, state.formant].join(',');
    const preset = field('voicePreset');
    preset.value = Array.from(preset.options).some(o => o.value === pair) ? pair : '';
    if (state.error && state.error !== previousError) window.showToast(state.error, 'error');
    previousError = state.error || '';
  }

  async function change(patch) {
    pending = {...pending, ...patch};
    if (busy) return;
    busy = true;
    try {
      while (pending) {
        const next = pending;
        pending = null;
        const state = await window.pywebview.api.voice(next);
        if (!pending) render(state);
      }
    } catch (error) {
      window.showToast(String(error), 'error');
    } finally {
      busy = false;
    }
  }
  window.renderVoiceStatus = state => { if (!busy) render(state); };
  window.refreshVoice = async () => {
    if (window.pywebview?.api?.voice) window.renderVoiceStatus(await window.pywebview.api.voice());
  };
  field('voiceQuick').onclick = () => change({enabled: !field('voiceEnabled').checked});
  field('voiceEnabled').onchange = event => change({enabled: event.target.checked});
  for (const key of parameters) field(key).oninput = event => {
    const value = Number(event.target.value);
    showValue(key, value);
    change({[key]: value});
  };
  field('voicePreset').onchange = event => {
    if (!event.target.value) return;
    const [pitch, formant] = event.target.value.split(',').map(Number);
    change({pitch, formant});
  };
  field('voiceReset').onclick = () => change({enabled: false, pitch: 0, formant: 0, wet: 100});
  if (window.pywebview?.api) window.refreshVoice();
  else window.addEventListener('pywebviewready', window.refreshVoice, {once: true});
})();
