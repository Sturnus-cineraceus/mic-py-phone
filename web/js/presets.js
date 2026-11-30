/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

(() => {
  const field = (name) => document.getElementById('preset' + name);
  const panel = document.getElementById('audioPresets');
  const select = field('Select');
  const name = field('Name');
  const confirmation = field('Confirmation');
  const status = field('Message');
  let busy = false;

  function renderControls() {
    const available = !busy && Boolean(window.pywebview?.api?.preset);
    const selected = available && Boolean(select.value);
    const named = available && Boolean(name.value.trim());
    for (const id of ['Apply', 'Update', 'Export', 'AskDelete', 'Delete']) {
      field(id).disabled = !selected;
    }
    for (const id of ['Rename', 'Duplicate']) field(id).disabled = !selected || !named;
    field('Create').disabled = !named;
    field('Import').disabled = !available;
    select.disabled = !available;
    name.disabled = !available;
  }

  function message(text) {
    status.textContent = text || '';
    status.hidden = !text;
  }

  async function refresh(preferred = select.value) {
    const data = await window.pywebview.api.preset('list', {});
    if (data.error) throw new Error(data.error);
    const initial = new Option('プリセットを選択', '');
    select.replaceChildren(initial, ...data.names.map((title) => new Option(title, title)));
    if (data.names.includes(preferred)) select.value = preferred;
    message(data.warning);
  }

  async function action(kind) {
    if (busy || !window.pywebview?.api?.preset) return;
    busy = true;
    confirmation.hidden = true;
    renderControls();
    try {
      if (kind === 'list') {
        await refresh();
        return;
      }
      const result = await window.pywebview.api.preset(kind, {selected: select.value, name: name.value});
      if (result.error) throw new Error(result.error);
      if (kind === 'apply') await refreshAllControls();
      if (['create', 'rename', 'duplicate'].includes(kind)) name.value = '';
      await refresh(result.name ?? select.value);
      if (result.name || kind === 'delete') {
        showToast({
          apply: 'プリセットを適用しました。', create: 'プリセットを保存しました。',
          update: 'プリセットを更新しました。', rename: '名前を変更しました。',
          duplicate: 'プリセットを複製しました。', delete: 'プリセットを削除しました。',
          import: 'プリセットを読み込みました。', export: 'プリセットを書き出しました。',
        }[kind]);
      }
    } catch (error) {
      message(error.message || String(error));
    } finally {
      busy = false;
      renderControls();
    }
  }

  for (const kind of ['apply', 'create', 'update', 'rename', 'duplicate', 'import', 'export', 'delete']) {
    field(kind[0].toUpperCase() + kind.slice(1)).addEventListener('click', () => action(kind));
  }
  field('AskDelete').addEventListener('click', () => {
    field('DeleteQuestion').textContent = '「' + select.value + '」を削除しますか？';
    confirmation.hidden = false;
    field('Keep').focus();
  });
  field('Keep').addEventListener('click', () => {
    confirmation.hidden = true;
    field('AskDelete').focus();
  });
  select.addEventListener('change', () => {
    confirmation.hidden = true;
    renderControls();
  });
  name.addEventListener('input', renderControls);
  panel.addEventListener('toggle', () => { if (panel.open) action('list'); });
  window.addEventListener('pywebviewready', () => { if (panel.open) action('list'); }, {once: true});
  renderControls();
})();
