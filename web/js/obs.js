(() => {
  const form = document.getElementById('obsForm');
  const fields = document.getElementById('obsFields');
  const status = document.getElementById('obsStatus');
  const url = document.getElementById('obsUrl');
  const open = document.getElementById('obsOpen');
  const toggle = document.getElementById('obsQuick');
  let state;

  async function request(api, action, data) {
    const result = await api.obs(action, data);
    if (typeof result?.enabled !== 'boolean' || !result.style) {
      throw new Error('字幕配信の状態を取得できませんでした。');
    }
    return result;
  }

  function render() {
    if (!state) {
      toggle.textContent = '字幕配信 状態不明';
      toggle.removeAttribute('aria-pressed');
      toggle.title = '字幕配信の状態を再確認します';
      return;
    }
    toggle.textContent = state.enabled ? '字幕配信 ON' : '字幕配信 OFF';
    toggle.setAttribute('aria-pressed', String(state.enabled));
    toggle.title = state.enabled ? '字幕配信を停止します' : '字幕配信を開始します';
    url.value = state.url;
    open.disabled = !state.enabled;
    for (const input of fields.querySelectorAll('[name]')) {
      input.value = state.style[input.name];
    }
  }

  async function update(action, data) {
    const api = window.pywebview?.api;
    if (!api?.obs) return;
    toggle.disabled = fields.disabled = true;
    let error;
    try {
      state = await request(api, action, data);
      error = state.error || state.message;
    } catch {
      error = '字幕配信の操作結果を確認できませんでした。';
      state = null;
      if (action !== 'status') {
        try {
          state = await request(api, 'status');
        } catch {
          // The next button press retries status without changing the service.
        }
      }
    }
    render();
    status.textContent = error || (state.enabled ? '字幕配信中' : '字幕配信停止中');
    if (error && document.getElementById('settingsView').hidden) window.showToast?.(error, 'error');
    fields.disabled = !state;
    toggle.disabled = false;
  }
  form.onsubmit = event => event.preventDefault();
  form.onchange = () => {
    if (fields.disabled || !form.reportValidity()) return;
    const style = {};
    for (const input of fields.querySelectorAll('[name]')) {
      style[input.name] = input.type === 'number' ? input.valueAsNumber : input.value;
    }
    update('configure', {enabled: state.enabled, style});
  };
  toggle.onclick = () => state
    ? update('configure', {enabled: !state.enabled, style: state.style})
    : update('status');
  open.onclick = () => update('open');
  document.getElementById('obsCopy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(url.value);
      window.showToast?.('URLをコピーしました。', 'success');
    } catch {
      url.select();
      status.textContent = '選択したURLを Ctrl+C でコピーしてください。';
    }
  };
  if (window.pywebview?.api) update('status');
  else window.addEventListener('pywebviewready', () => update('status'), {once:true});
})();
