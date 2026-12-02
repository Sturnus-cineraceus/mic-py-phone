/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

(() => {
  const byId = (id) => document.getElementById(id);
  const control = (id) => byId('asr' + id);
  const results = control('Results');
  const enabled = control('Enabled');
  const states = {
    idle: '停止中', loading: 'モデルを読み込み中', listening: '音声入力を処理中',
    recognizing: '認識中', draining: '残りの音声を処理中', stopped: '完了',
    cancelling: '中止中', cancelled: '中止しました', error: 'エラー',
  };
  const modelFeatures = {
    small: '標準',
    base: '軽量',
    'large-v3-turbo': '高精度',
  };
  const modelName = (model) => model === 'external' ? '既存モデル' : 'Whisper ' + model;
  let cursor = 0;
  let minimum = 0;
  let catalogKey = '';
  let initialized = false;
  let active = false;
  let pendingSettings = Promise.resolve();
  let settingsWrites = 0;
  let commandError = '';
  let deleting = '';
  let busy = false;
  let requestVersion = 0;

  async function call(action, data = {}) {
    const response = await window.pywebview.api.transcription(action, data);
    if (response.error && action !== 'status') throw new Error(response.error);
    return response;
  }

  function resetResults() {
    results.replaceChildren();
    cursor = 0;
  }

  async function command(action, data, done) {
    if (busy || !initialized) return;
    busy = true;
    requestVersion++;
    commandError = '';
    try {
      await pendingSettings;
      const response = await call(action, data);
      if (done) await done(response);
    } catch (error) {
      commandError = error.message || String(error);
    } finally {
      busy = false;
      await update(true);
    }
  }

  function timestamp(seconds) {
    const ms = Math.round(seconds * 1000);
    return [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60]
      .map((value) => String(value).padStart(2, '0')).join(':') + '.' + String(ms % 1000).padStart(3, '0');
  }

  function renderResults(data) {
    const follow = results.scrollHeight - results.scrollTop - results.clientHeight < 24;
    if (data.minimum !== minimum) {
      minimum = data.minimum;
      while (results.firstChild && Number(results.firstChild.dataset.id) < minimum) {
        results.firstChild.remove();
      }
    }
    for (const segment of data.segments) {
      if (segment.id <= cursor) continue;
      const row = document.createElement('li');
      row.dataset.id = segment.id;
      const time = document.createElement('time');
      time.textContent = timestamp(segment.start) + ' – ' + timestamp(segment.end);
      const transcript = document.createElement('span');
      transcript.textContent = segment.text;
      row.append(time, transcript);
      results.append(row);
      cursor = segment.id;
      if (results.childElementCount > 200) results.firstChild.remove();
    }
    const empty = results.childElementCount === 0;
    results.hidden = empty;
    control('Empty').hidden = !empty;
    for (const id of ['Copy', 'Clear', 'Save']) control(id).disabled = empty;
    if (follow) results.scrollTop = results.scrollHeight;
    const notices = [];
    if (data.dropped) notices.push('取りこぼした音声ブロック ' + data.dropped + ' 件');
    if (data.evicted) notices.push('保持上限により古い結果 ' + data.evicted + ' 件を削除しました');
    if (results.childElementCount === 200) notices.push('画面には最新 200 件を表示します');
    control('Notice').hidden = !notices.length;
    control('Notice').textContent = notices.join('。');
  }

  function renderModels(data) {
    const download = data.download;
    const downloading = ['downloading', 'cancelling'].includes(download.state);
    const key = JSON.stringify([data.models, data.model, data.root, data.external, data.active, download.state, download.model]);
    if (catalogKey !== key) {
      catalogKey = key;
      control('DeleteConfirmation').hidden = true;
      control('Catalog').replaceChildren(...data.models.map((model) => {
        const row = document.createElement('li');
        row.className = 'asr-row';
        const name = modelName(model.id);
        const selected = data.model === model.id;
        const label = document.createElement('span');
        const state = downloading && download.model === model.id ? 'ダウンロード中'
          : model.ready ? '導入済み' : model.installed ? '要再導入' : '未導入';
        label.textContent = [name, modelFeatures[model.id], Math.round(model.size / 1000000) + ' MB',
          state, selected ? '選択中' : ''].filter(Boolean).join(' · ');
        const actions = document.createElement('div');
        actions.className = 'asr-row';
        const select = document.createElement('button');
        select.type = 'button';
        select.textContent = '使用する';
        select.setAttribute('aria-label', name + ' を使用する');
        select.disabled = data.active || !model.ready || selected;
        select.addEventListener('click', () => command('select_model', {model: model.id}));
        const button = document.createElement('button');
        button.type = 'button';
        button.disabled = downloading || (model.installed && data.active);
        const canRetry = model.id === download.model && ['error', 'cancelled'].includes(download.state);
        button.textContent = model.installed ? '削除…' : canRetry ? '再試行' : 'ダウンロード';
        button.setAttribute('aria-label', name + ' ' + button.textContent);
        button.addEventListener('click', () => {
          if (model.installed) {
            deleting = model.id;
            control('DeleteQuestion').textContent = name + ' を削除しますか？';
            control('DeleteConfirmation').hidden = false;
            control('Keep').focus();
          } else {
            command('download', {model: model.id});
          }
        });
        actions.append(select, button);
        row.append(label, actions);
        return row;
      }));
    }
    control('DownloadRow').hidden = !downloading;
    control('DownloadCancel').disabled = download.state === 'cancelling';
    control('ChooseRoot').disabled = data.active || downloading;
    control('ChooseExternal').disabled = data.active;
    control('ChooseExternal').textContent = data.external ? 'フォルダーを変更' : 'フォルダーを指定';
    control('SelectExternal').disabled = data.active || !data.external || !!data.external_error || data.model === 'external';
    control('ClearExternal').disabled = data.active || !data.external;
    control('External').textContent = data.external || 'フォルダー未指定';
    control('ExternalState').textContent = [
      data.external && (data.external_error || '利用可能'),
      data.model === 'external' && '選択中',
    ].filter(Boolean).join(' · ');
    control('Progress').value = download.total ? 100 * download.received / download.total : 0;
    const labels = {
      downloading: '取得・検証中 ' + Math.floor(control('Progress').value) + '%',
      cancelling: 'ダウンロードを中止中', complete: 'モデルを取得しました',
      cancelled: 'ダウンロードを中止しました', error: download.error,
    };
    control('DownloadStatus').textContent = labels[download.state] || '';
  }

  let polling = false;
  let refreshRequested = false;
  async function update(immediate = false) {
    if (polling) {
      refreshRequested ||= immediate;
      return;
    }
    polling = true;
    const version = requestVersion;
    try {
      const data = await call('status', {after: cursor});
      if (version !== requestVersion || busy || settingsWrites) return;
      if (!data.models) throw new Error(data.error || '文字起こしの状態を取得できません');
      initialized = true;
      active = data.active;
      if (data.source) {
        control('Source').value = data.source;
        updateSourceFields();
      }
      control('Timestamps').checked = !!data.timestamps;
      control('Language').value = data.language;
      control('Device').value = data.device;
      control('Configuration').disabled = data.active;
      byId('micSettings').disabled = data.active;
      for (const id of ['SessionRoot', 'OpenSession']) control(id).disabled = data.active;
      control('RecordingPath').textContent = data.recording_path || data.session_root || '';
      const guide = !data.dependency ? '文字起こしには faster-whisper が必要です。'
        : data.model_error;
      byId('modelGuide').hidden = !guide;
      byId('guideText').textContent = guide || '';
      const selection = data.model ? modelName(data.model) : 'モデル未選択';
      control('SelectedModel').textContent = selection;
      byId('modelSummary').textContent = [selection, data.device?.toUpperCase()].filter(Boolean).join('  ·  ');
      byId('sessionActivity').textContent = data.active && data.recording_path ? 'セッション記録中' : '';
      const inputError = control('Source').value === 'wav'
        ? (data.wav ? '' : 'WAV ファイルを選択してください')
        : (data.mic_ready === false ? '入力マイクを選択してください' : '');
      enabled.textContent = data.active ? '停止' : '開始';
      enabled.title = data.active ? '受け付けた音声を最後まで認識します'
        : guide || inputError || '文字起こしを開始します';
      enabled.disabled = data.active ? ['draining', 'cancelling'].includes(data.state)
        : !!(guide || inputError);
      control('Device').disabled = data.active;
      control('Cancel').disabled = !data.active || data.state === 'cancelling';
      control('ChooseWav').disabled = data.active;
      control('Status').textContent = states[data.state] || data.state;
      control('WavPath').textContent = data.wav?.split(/[\\/]/).pop() || 'ファイル未選択';
      control('Root').textContent = data.root;
      control('Dependency').hidden = data.dependency;
      control('WavPath').title = data.wav || '';
      renderModels(data);
      renderResults(data);
      const error = [commandError, data.error,
        data.recording_error && ('セッション保存に失敗しました: ' + data.recording_error),
        data.recording_dropped && ('診断記録に欠落があります: ' + data.recording_dropped),
        data.preference_error].filter(Boolean).join(' / ');
      control('Error').hidden = !error;
      control('Error').textContent = error || '';
      const modelError = [commandError, data.preference_error].filter(Boolean).join(' / ');
      control('ModelError').hidden = !modelError;
      control('ModelError').textContent = modelError;
    } catch (error) {
      control('Error').hidden = false;
      control('Error').textContent = error.message || String(error);
    } finally {
      polling = false;
      if (refreshRequested) {
        refreshRequested = false;
        await update();
      }
    }
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const field = document.createElement('textarea');
      field.value = text;
      field.style.position = 'fixed';
      field.style.opacity = '0';
      document.body.append(field);
      field.select();
      try {
        if (!document.execCommand('copy')) throw new Error('コピーできませんでした');
      } finally {
        field.remove();
        control('Copy').focus();
      }
    }
  }

  const settings = () => ({
    source: control('Source').value,
    language: control('Language').value, device: control('Device').value,
  });
  function updateSourceFields() {
    control('WavRow').hidden = control('Source').value !== 'wav';
  }
  control('Source').addEventListener('change', updateSourceFields);
  function savePreference(action, values) {
    if (!initialized) return;
    requestVersion++;
    settingsWrites++;
    pendingSettings = pendingSettings.then(async () => {
      try {
        await call(action, values);
        commandError = '';
      } catch (error) {
        commandError = error.message;
      } finally {
        settingsWrites--;
      }
    });
    pendingSettings.then(() => update(true));
  }
  for (const name of ['Source', 'Language', 'Device']) {
    control(name).addEventListener('change', () => savePreference('configure', settings()));
  }
  control('Timestamps').addEventListener('change', () => savePreference('set_timestamps', {timestamps: control('Timestamps').checked}));
  enabled.addEventListener('click', () => {
    if (active) command('stop');
    else command('start', settings(), resetResults);
  });
  control('Cancel').addEventListener('click', () => command('cancel'));
  control('ChooseWav').addEventListener('click', () => command('choose_wav'));
  control('ChooseRoot').addEventListener('click', () => command('choose_root'));
  control('ChooseExternal').addEventListener('click', () => command('choose_external'));
  control('SelectExternal').addEventListener('click', () => command('select_model', {model: 'external'}));
  control('ClearExternal').addEventListener('click', () => command('clear_external'));
  control('DownloadCancel').addEventListener('click', () => command('cancel_download'));
  control('Keep').addEventListener('click', () => { control('DeleteConfirmation').hidden = true; });
  control('Delete').addEventListener('click', () => {
    control('DeleteConfirmation').hidden = true;
    command('delete', {model: deleting});
  });
  control('Clear').addEventListener('click', () => command('clear', {}, resetResults));
  control('Copy').addEventListener('click', () => command('copy', {timestamps: control('Timestamps').checked}, async (response) => {
    if (!response.copied) await copyText(response.text);
    showToast('認識結果をコピーしました。');
  }));
  control('Save').addEventListener('click', () => command('export', {format: control('Format').value.toLowerCase(), timestamps: control('Timestamps').checked}, (response) => {
    if (response.saved) showToast('認識結果を保存しました。');
  }));

  let savedPage = 0;
  let selectedSegment = null;
  async function loadPage() {
    const data = await call('session_page', {page: savedPage});
    selectedSegment = null;
    control('SessionDetail').textContent = '';
    control('Play').disabled = true;
    control('SessionInfo').style.whiteSpace = 'pre-wrap';
    control('SessionInfo').style.overflowWrap = 'anywhere';
    control('SessionInfo').textContent = JSON.stringify({id: data.manifest.id,
      started: data.manifest.started, state: data.manifest.state,
      model: data.manifest.metadata.model, count: data.count}, null, 2);
    control('PreviousPage').disabled = savedPage === 0;
    control('NextPage').disabled = (savedPage + 1) * 200 >= data.count;
    control('SavedResults').replaceChildren(...data.segments.map(segment => {
      const row = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = timestamp(segment.start) + ' – ' + timestamp(segment.end) + ' ' + segment.text;
      button.addEventListener('click', () => command('session_detail', {utterance_id: segment.utterance_id}, response => {
        selectedSegment = segment;
        control('Play').disabled = false;
        control('SessionDetail').textContent = JSON.stringify(response.events, null, 2);
      }));
      row.append(button);
      return row;
    }));
  }
  control('SessionRoot').addEventListener('click', () => command('choose_session_root'));
  control('OpenSession').addEventListener('click', () => command('open_session', {}, async response => {
    if (response.selected) { savedPage = 0; await loadPage(); }
  }));
  control('PreviousPage').addEventListener('click', () => command('session_page', {}, async () => { savedPage--; await loadPage(); }));
  control('NextPage').addEventListener('click', () => command('session_page', {}, async () => { savedPage++; await loadPage(); }));
  control('Play').addEventListener('click', () => {
    if (!selectedSegment) return;
    const context = Math.max(0, Math.min(10, Number(control('Context').value) || 0));
    command('play_session', {route: control('PlaybackRoute').value,
      start: Math.max(0, selectedSegment.start - context), end: selectedSegment.end + context});
  });
  control('StopPlayback').addEventListener('click', () => command('stop_playback'));

  function init() {
    update();
    setInterval(update, 350);
  }
  if (window.pywebview?.api) init();
  else window.addEventListener('pywebviewready', init, {once: true});
})();
