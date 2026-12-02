# Live Subtitle Generator

マイクや WAV ファイルの音声を文字起こしし、字幕を作成できる無料の Windows アプリです。モデルをダウンロードした後は、ローカル環境で文字起こしできます。

## ダウンロードと利用開始

Windows 11 または Windows 10 22H2 の x64 に対応しています。

1. [GitHub Releases](https://github.com/Sturnus-cineraceus/mic-py-phone/releases) を開き、公開されている Windows x64 セットアップをダウンロードします。セットアップが公開されていない場合は、公開をお待ちください。
2. セットアップを実行し、画面の案内に従ってインストールします。初回はインターネット接続が必要です。不足するランタイムの導入を案内された場合は、先に導入してください。
3. スタートメニューから起動し、「モデル管理」で Whisper モデルをダウンロードします。利用できるモデルをまだ選択していなければ、取得したモデルが自動で選択されます。
4. マイクまたは WAV を選び、言語を選んで「開始」を押します。

詳しい手順、更新方法、GPU の設定と困ったときの対処は [ユーザーガイド](docs/user-guide.md) を参照してください。

## 主な機能

- マイクや WAV のローカル文字起こし、TXT・SRT・JSON への保存
- ブラウザソースに対応したアプリへの字幕配信
- WAV・MP3 録音、音質調整、音声バイパスとボイスチェンジャー
- 音声プリセット、ホットキー、通知領域からの操作

![文字起こし画面](docs/development/archive/assets/transcript-900.png)

画面イメージ（過去のデザイン）

## ドキュメント

- [ユーザーガイド](docs/user-guide.md)：インストールと操作方法
- [開発者ガイド](docs/developer-guide.md)：開発環境、テストとビルド
- [変更履歴](CHANGELOG.md)
- [コントリビューション](CONTRIBUTING.md)

## ライセンス

Copyright (c) 2026 frontier lord

GNU General Public License version 3 またはそれ以降（`GPL-3.0-or-later`）で提供します。本文は [LICENSE](LICENSE) を参照してください。過去に MIT License で公開された版について、既に付与された許諾は取り消されません。バイナリの再配布条件は [Windows バイナリの公開](docs/windows-release.md) を参照してください。
