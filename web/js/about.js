/*
 * Copyright (c) 2026 frontier lord
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

(() => {
  const api = () => window.pywebview.api;
  const link = element('aboutRepository');
  const dialog = element('aboutDialog');
  const title = element('aboutDocumentTitle');
  const body = element('aboutDocumentBody');
  const notices = element('aboutNotice');
  let documents = [];
  let request = 0;

  async function loadAbout() {
    try {
      const {name, license, repository, build} = await api().get_about_info();
      element('aboutName').textContent = name;
      element('appVersion').textContent = `v${build.application_version}`;
      element('aboutLicense').textContent = license;
      element('buildInfo').textContent = JSON.stringify(build, null, 2);
      link.href = repository;
      link.hidden = false;
    } catch (error) {
      element('appVersion').textContent = 'アプリケーション情報を取得できません';
    }
  }

  link.addEventListener('click', async event => {
    event.preventDefault();
    try {
      if (await api().open_about_repository()) return;
    } catch (error) {
      // Report bridge and browser failures in the same way.
    }
    window.showToast('既定のブラウザーを開けませんでした。', 'error');
  });
  link.addEventListener('auxclick', event => event.preventDefault());

  function display(text) {
    body.textContent = text;
    body.scrollTop = 0;
  }

  notices.addEventListener('change', () => display(documents[notices.selectedIndex].text));
  for (const button of document.querySelectorAll('[data-about-document]')) {
    button.addEventListener('click', async () => {
      const current = ++request;
      title.textContent = button.textContent;
      notices.hidden = true;
      display('読み込み中…');
      dialog.showModal();
      try {
        const result = await api().get_about_documents(button.dataset.aboutDocument);
        if (!dialog.open || current !== request) return;
        documents = result;
        notices.replaceChildren(...documents.map(file => new Option(file.name)));
        notices.hidden = documents.length < 2;
        display(documents[0].text);
      } catch (error) {
        if (dialog.open && current === request) display('文書を読み込めませんでした。');
      }
    });
  }

  if (window.pywebview?.api) loadAbout();
  else window.addEventListener('pywebviewready', loadAbout, {once: true});
})();
