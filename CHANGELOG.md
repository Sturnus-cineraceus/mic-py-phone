# Changelog

## [Unreleased]

### Changed

- pymic のライセンスを MIT License から GPL-3.0-or-later に変更。

## [0.2.0]

### Added

- マイクと WAV からのローカル文字起こし、タイムスタンプ付き結果の表示、TXT・SRT・JSON 出力。
- Whisper モデルの管理、認識言語と演算デバイスの設定。
- 音声バイパス、録音、音質調整、プリセットおよび設定の保存。
- 診断セッションの音声・認識結果の保存と再生。
- Windows の通知領域、ホットキー、PyInstaller による配布ビルド。
- VERSION を使ったバージョン管理とビルド情報の表示。

### Changed

- 文字起こしを中心とした画面と設定に再構成。

### Fixed

- セッション保存の終了処理とエラー通知を修正。
