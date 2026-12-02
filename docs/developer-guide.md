# 開発者ガイド

変更の進め方とレビューは [コントリビューション](../CONTRIBUTING.md)、構成の詳細は [アーキテクチャ](architecture.md) を参照してください。

## 開発環境と起動

Windows x64、Python 3.14、Git、Microsoft Edge WebView2 Runtime を使用します。PowerShell でリポジトリのルートから実行します。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt -r requirements-asr.txt
.\.venv\Scripts\python -m pymic
```

`python main.py` でも起動できます。既存拡張との互換性のためパッケージ名は `pymic` です。ソース版で変声を使うには Visual Studio 2022 Build Tools の「C++ によるデスクトップ開発」を導入し、`.\build_tools\build_voice.cmd` を実行します。Windows 以外では必要に応じて pywebview の GUI バックエンドを指定します。

## ディレクトリ構成

- `main.py`：起動入口
- `pymic/`：アプリ本体、音声処理、認識、設定など
- `web/`：画面とブラウザソース用の字幕表示
- `tests/`：自動テスト
- `build_tools/`、`build_dist.py`：ビルドと配布資材
- `docs/`：現行文書と設計記録

音声ソース、処理段、Sink、文字起こしエンジンの追加は [拡張契約](extension-contracts.md) を参照してください。

## テストと開発用ビルド

```powershell
.\.venv\Scripts\python -m pytest -q
.\build_tools\check.ps1
.\build_tools\build_voice.cmd
.\.venv\Scripts\python build_dist.py --mode both
```

`check.ps1` は Ruff と pytest を実行します。`-Browser` で Chromium を `build/playwright/` に導入して画面テストを追加し、既存の Chromium は `PYMIC_TEST_BROWSER` で指定できます。`-Build` で検査後にビルドします。通常の pytest は物理デバイスや実モデルを使用しません。実機確認を含む詳細は [テストと検証](testing.md) を参照してください。

ビルド出力は `dist/LiveSubtitleGenerator/LiveSubtitleGenerator.exe` と `dist/LiveSubtitleGenerator.exe` です。`--mode onedir` または `--mode onefile` で片方を選び、`--without-asr` で文字起こしを省けます。同名の出力は置き換えられるため、残したいデータは事前に退避してください。開発用ビルドは設定、ログ、モデルを EXE の隣に保存します。ワンフォルダー版の移動時は `_internal/` も移動してください。

配布用ビルドと Inno Setup の手順は [Windows バイナリの公開](windows-release.md) にまとめています。

## バージョンと変更履歴

SemVer を採用し、リリースごとにルートの `VERSION` を更新します。0.x.x では互換性の変更もあり得ます。コミットやビルドによる自動更新は行いません。変更は [CHANGELOG](../CHANGELOG.md) の Unreleased に記録し、リリース時に該当バージョンへ移します。公開日が未確定の場合は記載しません。

タグは `v0.2.0` のように VERSION の先頭に `v` を付けます。ビルド対象の HEAD に一致するタグがあり、追跡対象と未追跡の変更がない場合のみ release、それ以外や Git 情報を取得できない場合は development です。ビルド時にコミット ID、dirty 状態、UTC ビルド日時、依存ライブラリの情報を保存します。ソース実行時は現在の Git 状態を取得します。

## 設計と今後の方針

改修単位の設計書の作成と完了後の保管は [設計書の管理方法](development/README.md) に従います。将来の方向性は [ロードマップ](roadmap.md) を参照してください。
