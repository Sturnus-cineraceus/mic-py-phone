# pymic のパッケージ構造

- 管理番号 0009
- 作成日 2026-12-01
- ステータス 実装中
- 対象バージョン 0.3.1

## 背景と目的

GUI、音声処理、認識、診断、設定の実装が `pymic/` の直下に並ぶため、機能の変更範囲をファイル名と import から個別に読み取る必要がある。
特に `transcription.py` は認識方式、発話区間化、リサンプリング、ワーカーを持ち、`diagnostics.py` は診断記録と字幕の時刻整形を兼ねている。
録音とデスクトップも、配布先のパス解決のためにモデル管理を読み込む。
責務ごとに実装を配置し、音声処理と認識をそれぞれ独立してたどれる構造にする。

## 現行の依存関係

起動時は `app → api` を経由し、API が設定、バイパス、録音、文字起こし操作、OBS 配信を組み立てる。
バイパスと文字起こしセッションは Pipeline を共有し、Pipeline は DSP 段を使う。
文字起こし操作はモデル管理とセッションを呼び、セッションは認識ワーカーと診断保存を管理する。
ワーカーと VAD は、音声統計や時刻の取得に診断モジュールを使う。
静的 import（関数内を含む）を調べた範囲では各機能モジュールに循環はない。
トップレベルの `__init__.py` は `app` と `api` を即座に読み込むため、バージョン情報や個別の拡張クラスを参照するだけでもアプリ全体が読み込まれる。

## 配置と責務

以下の移動元と移動先は `pymic/` からの相対パス。

| 責務 | 移動元 | 移動先 |
| --- | --- | --- |
| デバイス、音声入力、Pipeline、Sink、バイパス | `audio_device.py`, `audio_sources.py`, `pipeline.py`, `sink_manager.py`, `bypass_controller.py` | `audio/device.py`, `audio/sources.py`, `audio/pipeline.py`, `audio/sinks.py`, `audio/bypass.py` |
| 単体の音声ストリーム CLI、音声統計 | `audio_pipeline.py`, `diagnostics.py` の統計関数 | `audio/legacy_cli.py`, `audio/metrics.py` |
| DSP 段とノイズ低減 | `processors.py`, `noise_reduction.py` | `dsp/processors.py`, `dsp/noise_reduction.py` |
| 認識エンジン、VAD、リサンプリング、認識ワーカー | `transcription.py` | `transcription/engine.py`, `transcription/vad.py`, `transcription/resampler.py`, `transcription/worker.py` |
| 認識モデルの検証と取得 | `model_manager.py` | `transcription/model_manager.py` |
| 文字起こしの開始と終了、診断保存と再生、UI 操作の調停 | `transcription_session.py`, `diagnostics.py`, `transcription_controls.py` | `session/transcription.py`, `session/diagnostics.py`, `session/controls.py` |
| 字幕の時刻整形と文字起こし結果の書式 | `diagnostics.py`, `transcription_session.py` の整形処理 | `subtitle.py` |
| OBS ブラウザソースへの字幕配信 | `subtitles.py` | `obs.py` |
| 録音と FFmpeg 変換 | `recorder.py` | `recording.py` |
| 設定とプリセット | `settings_manager.py`, `presets.py` | `config/settings.py`, `config/presets.py` |
| 通知領域とホットキー | `desktop.py`, `hotkeys.py` | `platform/desktop.py`, `platform/hotkeys.py` |
| ソース、同梱リソース、配布先のパス | `model_manager.py` のパス関数と各利用元のパス計算 | `paths.py` |

`app.py`、`api.py`、`__main__.py`、`version.py` は直下に置く。
録音、OBS 配信、字幕整形はそれぞれ一つのモジュールで実装をたどれるため、直下に置く。
通常の録音と診断音声は保存形式とライフサイクルが異なるため、それぞれの機能に置く。
診断ジャーナルからの書き出しはストリーミング処理を維持し、字幕の時刻整形を通常のエクスポートと共有する。

## 依存方向と移行

主要な依存方向は `api → session → transcription`、`session → audio → dsp`、`recording → audio` とする。
認識処理と診断保存が共有する音声統計は `audio.metrics` に置き、認識処理から診断保存への import を解消する。
診断の記録は既存の注入先に渡す。
OBS 配信とセッションは API がコールバックで接続する。
パス解決を `paths.py` に置くことで、録音とデスクトップがモデル管理を介さずに配布先を取得できる。

実装、テスト、開発ツールは新しい実装モジュールを直接 import する。
拡張契約で参照していた旧 import、`pymic.Api` と `pymic.main`、単体の音声ストリーム CLI の旧起動方法には互換経路を設ける。
JavaScript 側の API、設定とセッションの形式、コールバックやワーカーの処理順、ビルドの入口と配布形式を維持する。

## 影響範囲と検証

音声入力と Sink は `test_audio_sources`、DSP は `test_processors` と `test_presets`、認識は `test_transcription` と `test_streaming_resampler` に対応する。
セッションと認識 API は `test_diagnostics` と `test_transcription_app`、録音、OBS、設定、デスクトップは対応する既存テストで検証する。
API と音声経路をまたぐ統合テストやブラウザテストがあるため、テストの配置を維持して import とパッチ先を更新する。

実装前の基準は通常の pytest が 101 件成功、ブラウザ用の 3 件がスキップとなった。
既存の Chromium を指定した全テストは 104 件成功し、Ruff の解析と整形チェックも通過した。
実装後は同じテストを実行し、ソースの静的 import グラフ、モジュールの読み込み、拡張契約の互換経路を確認する。

PyInstaller は引き続き `main.py` を入口にし、静的 import で新しいモジュールを収集する。
既存の WebRTC VAD hook と faster-whisper のデータ、CTranslate2 のバイナリ収集を検証する。
ソースと Windows の両配布形式で起動を確認し、`web/`、OBS 字幕リソース、FFmpeg、バージョン情報の参照先を確認する。
物理デバイスや認識モデルでの確認は実施条件と結果を記録する。
