(() => {
  const form = document.getElementById('obsForm');
  const fields = document.getElementById('obsFields');
  const status = document.getElementById('obsStatus');
  const url = document.getElementById('obsUrl');
  const open = document.getElementById('obsOpen');
  async function update(action) {
    const api = window.pywebview?.api;
    if (!api?.obs) return;
    const data = {enabled: form.elements.enabled.checked, style: {}};
    for (const input of fields.querySelectorAll('[name]:not([name=enabled])')) {
      data.style[input.name] = input.type === 'number' ? input.valueAsNumber : input.value;
    }
    fields.disabled = true;
    try {
      const result = await api.obs(action, data);
      url.value = result.url;
      form.elements.enabled.checked = result.enabled;
      open.disabled = !result.enabled;
      for (const [key, value] of Object.entries(result.style)) form.elements[key].value = value;
      status.textContent = result.error || result.message || (result.enabled ? '字幕配信中' : '字幕配信停止中');
    } catch (error) {
      status.textContent = error.message;
    } finally {
      fields.disabled = false;
    }
  }
  form.onsubmit = event => event.preventDefault();
  form.onchange = () => { if (form.reportValidity()) update('configure'); };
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
