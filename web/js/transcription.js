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
  let cursor = 0;
  let minimum = 0;
  let catalogKey = '';
  let initialized = false;
  let commandError = '';
  let deleting = '';
  let busy = false;
  let requestVersion = 0;

  function switchView(view) {
    for (const id of ['audioView', 'transcriptView', 'desktopView']) {
      byId(id).hidden = id !== view;
      byId(id + 'Button').setAttribute('aria-pressed', String(id === view));
    }
  }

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
      const response = await call(action, data);
      if (done) await done(response);
    } catch (error) {
      commandError = error.message || String(error);
      if (action === 'start') control('Models').open = true;
    } finally {
      busy = false;
      await update();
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
    const key = JSON.stringify([data.models, data.active, downloading, download.state, download.model]);
    if (catalogKey !== key) {
      catalogKey = key;
      control('Catalog').replaceChildren(...data.models.map((model) => {
        const row = document.createElement('li');
        row.className = 'asr-row';
        const label = document.createElement('span');
        const state = model.ready ? '導入済み' : model.installed ? '要再導入' : '未導入';
        label.textContent = 'Whisper ' + model.id + ' · ' + Math.round(model.size / 1000000) + ' MB · ' + state;
        const button = document.createElement('button');
        button.type = 'button';
        button.disabled = downloading || (model.installed && data.active);
        const canRetry = model.id === download.model && ['error', 'cancelled'].includes(download.state);
        button.textContent = model.installed ? '削除…' : canRetry ? '再試行' : 'ダウンロード';
        button.setAttribute('aria-label', 'Whisper ' + model.id + ' ' + button.textContent);
        button.addEventListener('click', () => {
          if (model.installed) {
            deleting = model.id;
            control('DeleteQuestion').textContent = 'Whisper ' + model.id + ' を削除しますか？';
            control('DeleteConfirmation').hidden = false;
            control('Keep').focus();
          } else {
            command('download', {model: model.id});
          }
        });
        row.append(label, button);
        return row;
      }));
    }
    control('DownloadRow').hidden = !downloading;
    control('DownloadCancel').disabled = download.state === 'cancelling';
    control('ChooseRoot').disabled = data.active || downloading;
    control('ChooseExternal').disabled = data.active;
    control('Progress').value = download.total ? 100 * download.received / download.total : 0;
    const labels = {
      downloading: '取得・検証中 ' + Math.floor(control('Progress').value) + '%',
      cancelling: 'ダウンロードを中止中', complete: 'モデルを取得しました',
      cancelled: 'ダウンロードを中止しました', error: download.error,
    };
    control('DownloadStatus').textContent = labels[download.state] || '';
  }

  let polling = false;
  async function update() {
    if (polling) return;
    polling = true;
    const version = requestVersion;
    try {
      const data = await call('status', {after: cursor});
      if (version !== requestVersion || busy) return;
      if (!data.models) throw new Error(data.error || '文字起こしの状態を取得できません');
      if (!initialized) {
        initialized = true;
        control('Model').value = data.model;
        control('Language').value = data.language;
        control('Device').value = data.device;
      }
      control('Configuration').disabled = data.active;
      enabled.checked = data.active && !['draining', 'cancelling'].includes(data.state);
      enabled.disabled = !data.active && !data.dependency || ['draining', 'cancelling'].includes(data.state);
      control('Cancel').disabled = !data.active || data.state === 'cancelling';
      control('ChooseWav').disabled = data.active;
      control('Status').textContent = states[data.state] || data.state;
      control('WavPath').textContent = data.wav || 'ファイル未選択';
      control('Root').textContent = data.root;
      control('External').textContent = data.external || 'フォルダー未指定';
      control('Dependency').hidden = data.dependency;
      if (!data.dependency) control('Models').open = true;
      renderModels(data);
      renderResults(data);
      const error = commandError || data.error || data.preference_error;
      control('Error').hidden = !error;
      control('Error').textContent = error || '';
    } catch (error) {
      control('Error').hidden = false;
      control('Error').textContent = error.message || String(error);
    } finally {
      polling = false;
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

  byId('audioViewButton').addEventListener('click', () => switchView('audioView'));
  byId('transcriptViewButton').addEventListener('click', () => { switchView('transcriptView'); update(); });
  byId('desktopViewButton').addEventListener('click', () => switchView('desktopView'));
  const settings = () => ({
    source: control('Source').value, model: control('Model').value,
    language: control('Language').value, device: control('Device').value,
  });
  control('Source').addEventListener('change', () => {
    control('WavRow').hidden = control('Source').value !== 'wav';
  });
  for (const name of ['Source', 'Model', 'Language', 'Device']) {
    control(name).addEventListener('change', async () => {
      if (!initialized) return;
      try {
        await call('configure', settings());
        commandError = '';
      } catch (error) {
        commandError = error.message;
      }
    });
  }
  enabled.addEventListener('change', () => {
    if (enabled.checked) {
      command('start', settings(), resetResults);
    } else {
      command('stop');
    }
  });
  control('Cancel').addEventListener('click', () => command('cancel'));
  control('ChooseWav').addEventListener('click', () => command('choose_wav'));
  control('ChooseRoot').addEventListener('click', () => command('choose_root'));
  control('ChooseExternal').addEventListener('click', () => command('choose_external', {}, (response) => {
    if (response.selected) control('Model').value = 'external';
  }));
  control('DownloadCancel').addEventListener('click', () => command('cancel_download'));
  control('Keep').addEventListener('click', () => { control('DeleteConfirmation').hidden = true; });
  control('Delete').addEventListener('click', () => {
    control('DeleteConfirmation').hidden = true;
    command('delete', {model: deleting});
  });
  control('Clear').addEventListener('click', () => command('clear', {}, resetResults));
  control('Copy').addEventListener('click', () => command('copy', {}, async (response) => {
    if (!response.copied) await copyText(response.text);
    showToast('認識結果をコピーしました。');
  }));
  control('Save').addEventListener('click', () => command('export', {format: control('Format').value.toLowerCase()}, (response) => {
    if (response.saved) showToast('認識結果を保存しました。');
  }));

  function init() {
    update();
    setInterval(update, 350);
  }
  if (window.pywebview?.api) init();
  else window.addEventListener('pywebviewready', init, {once: true});
})();
