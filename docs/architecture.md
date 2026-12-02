# アーキテクチャ

`pymic.app` が pywebview と Python API を接続し、`web/` の画面が API を呼び出す。`pymic.api` はデバイス、バイパス、録音、文字起こし、字幕などの操作を仲介する。

## 実装の配置

| 配置（`pymic/` 以下） | 責務 |
| --- | --- |
| [`audio/`](../pymic/audio) | デバイス、入力ソース、バイパス、処理パイプライン、Sink への配信、音声統計 |
| [`dsp/`](../pymic/dsp) | ゲート、コンプレッサー、フィルター、リミッターなどの処理段 |
| [`transcription/`](../pymic/transcription) | 認識エンジン、VAD、16 kHz へのリサンプリング、ワーカー、モデル管理 |
| [`session/`](../pymic/session) | 文字起こしの開始と終了、診断ジャーナルと診断音声、保存済み音声の再生、関連する GUI 操作の調停 |
| [`recording.py`](../pymic/recording.py) | 通常録音、WAV 保存、FFmpeg による変換 |
| [`subtitle.py`](../pymic/subtitle.py) | タイムスタンプと TXT、SRT、JSON の整形 |
| [`obs.py`](../pymic/obs.py) | ブラウザソース向けの HTTP、SSE 配信と字幕スタイル |
| [`config/`](../pymic/config) | 設定と DSP プリセットの保存 |
| [`desktop/`](../pymic/desktop) | Windows の通知領域とグローバルホットキー |
| [`paths.py`](../pymic/paths.py)、[`version.py`](../pymic/version.py) | ソース、同梱リソース、実行ファイルに対するパス解決とビルド情報 |

## 依存方向

`session` が `audio` の入力と処理パイプラインを組み立て、`transcription` のワーカーを起動する。
`audio.pipeline` が `dsp` の処理段を呼び、`transcription` と診断保存は `audio.metrics` の音声統計を使う。
認識ワーカーは注入された診断先にイベントを渡す。
API が認識セッションに字幕配信のコールバックを渡す。
通常録音は `audio` の入力またはバイパスから音声を受け取る。

ソース版と配布版は `app.main` を入口とする。
`paths.RESOURCE_ROOT` はソースまたは展開済みバンドルのルートを指し、`web/` の読み込みに使う。
`paths.application_directory()` は設定やモデルの相対パスを解決するための基準を返す。
セットアップ版では `%LOCALAPPDATA%\Live Subtitle Generator`、開発用ビルドでは EXE のディレクトリ、ソース版ではリポジトリのルートを使う。

## 音声の処理経路

マイクまたは WAV の入力は音声処理パイプラインを通る。バイパス中は処理後のマイク音声を出力し、文字起こしと共有できる。音声認識は有界キューとワーカーを使って音声処理から分離し、モノラル化と 16 kHz への変換、VAD による区間化、ローカルモデルでの認識を行う。停止は受付済み音声を処理し、中止は未処理の仕事を打ち切る。確定結果は画面とエクスポート、必要に応じてローカルの字幕配信に渡す。

バイパスの出力は、既存の音質補正の後で分岐する。
録音 Sink と認識用 AudioFrame は従来の補正済み音声を受け取り、診断用の raw はマイク入力を保持する。
出力専用の VoiceRoute が変声、遅延を合わせた原音との合成、ピーク制限を行い、モニター消音とチャネル割当を経て出力デバイスに渡す。
変声の無効時は従来のバイパス出力を使う。

ソース、処理段、Sink、認識エンジンの責務と追加方法は [拡張契約](extension-contracts.md)、セッション形式と再実行は [文字起こし診断](transcription-diagnostics.md) を参照する。モデルの選定と測定の過去の根拠は [文字起こし設計の記録](development/archive/0004-transcription-design.md) にある。
