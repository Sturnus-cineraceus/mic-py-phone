# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os

import pytest

from pymic import about
from pymic.api import Api
from pymic.version import read_version


def test_source_about_uses_project_documents_and_default_browser(monkeypatch):
    info = Api.get_about_info(None)
    assert info["name"] == about.APP_NAME
    assert info["license"] == "GPL-3.0-or-later"
    assert info["build"]["application_version"] == read_version()
    for key, name in (("license", "LICENSE"), ("changelog", "CHANGELOG.md")):
        assert Api.get_about_documents(None, key) == [
            {
                "name": name,
                "text": (about.RESOURCE_ROOT / name).read_text(encoding="utf-8"),
            }
        ]
    index, *_ = about.about_documents("third-party")
    assert index["name"] == about.THIRD_PARTY_INDEX and "pywebview" in index["text"]

    opened = []

    def open_browser(url):
        opened.append(url)
        return True

    monkeypatch.setattr(about.webbrowser, "open", open_browser)
    assert Api.open_about_repository(None)
    assert opened == [info["repository"]]
    with pytest.raises(ValueError, match="Unknown About document"):
        about.about_documents("../LICENSE")


def test_frozen_about_uses_only_bundled_documents(tmp_path, monkeypatch):
    monkeypatch.setattr(about, "RESOURCE_ROOT", tmp_path)
    monkeypatch.setattr(about.sys, "frozen", True, raising=False)
    licenses = tmp_path / "licenses"
    licenses.mkdir()
    (licenses / about.APP_LICENSE_FILE).write_text(
        "Application license", encoding="utf-8"
    )
    (licenses / about.THIRD_PARTY_INDEX).write_text(
        "Bundled packages", encoding="utf-8"
    )
    (licenses / "package").mkdir()
    (licenses / "package" / "NOTICE").write_text("Package notice", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("Release notes", encoding="utf-8")
    assert about.about_documents("license")[0]["text"] == "Application license"
    assert about.about_documents("changelog")[0]["text"] == "Release notes"
    assert about.about_documents("third-party") == [
        {"name": about.THIRD_PARTY_INDEX, "text": "Bundled packages"},
        {"name": "package/NOTICE", "text": "Package notice"},
    ]


def test_about_dialogs_and_navigation():
    executable = os.getenv("PYMIC_TEST_BROWSER")
    if not executable:
        pytest.skip("PYMIC_TEST_BROWSER is not set")
    playwright = pytest.importorskip("playwright.sync_api")
    info = about.about_info()
    documents = {
        key: about.about_documents(key)
        for key in ("license", "changelog", "third-party")
    }
    with playwright.sync_playwright() as session:
        browser = session.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 520, "height": 480}, offline=True)
        page.add_init_script(
            f"""
            window.pywebview = {{api: {{
              async get_about_info() {{ return {json.dumps(info)}; }},
              async get_about_documents(document) {{ return {json.dumps(documents)}[document]; }},
              async open_about_repository() {{ window.repositoryOpened = true; return true; }},
            }}}};
            """
        )
        page.goto((about.RESOURCE_ROOT / "web/index.html").as_uri())
        page.get_by_role("button", name="設定", exact=True).click()
        page.get_by_role("button", name="アプリケーション情報", exact=True).click()
        playwright.expect(page.locator("#aboutName")).to_have_text(info["name"])
        playwright.expect(page.locator("#appVersion")).to_have_text(
            f"v{read_version()}"
        )
        playwright.expect(page.locator("#aboutLicense")).to_have_text(info["license"])
        repository = page.get_by_role("link", name="GitHub リポジトリ")
        playwright.expect(repository).to_have_attribute("href", info["repository"])
        repository.click()
        assert page.evaluate("window.repositoryOpened")

        dialog = page.get_by_role("dialog")
        body = page.locator("#aboutDocumentBody")
        for key, title in (
            ("license", "ライセンス全文"),
            ("changelog", "変更履歴（CHANGELOG）"),
            ("third-party", "サードパーティライセンス"),
        ):
            button = page.get_by_role("button", name=title, exact=True)
            button.click()
            playwright.expect(dialog).to_have_accessible_name(title)
            playwright.expect(body).to_have_text(documents[key][0]["text"])
            if key == "license":
                assert body.evaluate("(node) => node.scrollHeight > node.clientHeight")
            if key == "third-party":
                page.get_by_label("通知ファイル").select_option(index=1)
                playwright.expect(body).to_have_text(documents[key][1]["text"])
            page.keyboard.press("Escape")
            playwright.expect(dialog).to_be_hidden()
            playwright.expect(button).to_be_focused()
            playwright.expect(page.locator("#aboutView")).to_be_visible()
        browser.close()
