# テストと検証

Windows では README の仮想環境に開発依存を導入し、`.\build_tools\check.ps1` を実行する。Ruff と pytest を実行する。`-Browser` は Chromium を用いたモック API の画面テストを追加する。`-Build` は検査後に配布物をビルドする。通常の自動テストは物理デバイスや実モデルの代替にはならない。

実機確認では、対象の配布物を別ディレクトリで起動し、モデルの明示的な導入、WAV とマイクの認識、入出力と録音、デバイス再取得、トレイとホットキーを変更範囲に応じて確認する。OBS の確認は [接続手順](obs.md)、音声セッションの再実行と品質評価は [診断](transcription-diagnostics.md) を参照する。実施条件、未実施項目と結果を区別する。

録音画面を確認するときは、起動直後に保存ダイアログを開いてキャンセルし、再度開いて録音を開始する。
録音中の表示と経過時間、停止後の WAV 保存、MP3 変換中の開始ボタンを確認する。
トレイまたはホットキーから開始した場合も、メイン画面に状態と経過時間が反映されることを確認する。

## 配布ファイルとライセンス

録音の MP3 変換は PyAV の LAME エンコーダーを使う。
自動テストでは合成音を使い、モノラル、ステレオ、複数チャンネル入力から得た MP3 の再生時間と、変換に失敗した場合の WAV の保持を確認する。

PyInstaller はブートローダーと Python ランタイム、pywebview とその Windows バックエンド、音声および認識ライブラリを収録する。
`main.py` からたどれる `pymic` のサブパッケージは静的 import で収集する。
WebRTC VAD のメタデータは専用 hook で、認識依存を含むビルドで使う Silero VAD のデータと CTranslate2 のバイナリはビルドオプションで収集する。
配布検査では `web/` の画面と OBS 字幕資産、`VERSION`、`build-info.json`、`CHANGELOG.md`、ライセンス表記、PyAV の共有 DLL を確認する。
`--distribution` では標準版の x64 PortAudio を確認し、別アーキテクチャの PortAudio、ASIO 版、cuDNN DLL の混入を検査する。
単一 EXE 版では、同梱リソースを起動時の展開先から参照する。

PyInstaller が収集したファイルをインストール済みパッケージのファイル記録と照合し、該当パッケージの版とライセンスを `THIRD-PARTY.txt` に出力する。
同じパッケージの `.dist-info` に登録されたライセンス本文や NOTICE と、Python ランタイム、PyInstaller ブートローダー、Signalsmith のライセンスを収録する。
ONNX Runtime は wheel 内の `LICENSE` と `ThirdPartyNotices.txt` を収録する。
CTranslate2 と tokenizers で wheel の通知がない場合は、同じ版の上流ライセンスを補う。
PyAV の共有 DLL は検証済み wheel の DLL 一覧と SHA-256 を照合し、FFmpeg とネイティブ依存の通知を `licenses/av-native/` に追加する。
WebView2 SDK の DLL は公式 NuGet パッケージと照合し、SDK のライセンスと通知を `licenses/webview2-sdk/` に収録する。
標準版の x64 PortAudio は sounddevice が指定する DLL の SHA-256 と照合し、`licenses/portaudio/` に MIT の本文とソースの取得先を収録する。
配布検査では、展開されるファイルに Python キャッシュや NumPy のテスト用拡張が含まれず、PYZ にテストおよびビルド専用モジュールが含まれないことも確認する。
配布版では、設定の「アプリケーション情報」からアプリケーションのライセンス、変更履歴、サードパーティライセンス一覧と個別の通知を開き、内容とウィンドウタイトルの版を確認する。
ソース実行時は、開発環境にインストールされた実行用パッケージと利用できるローカル資材のライセンスを表示する。
単一 EXE 版ではライセンス一式が内部アーカイブに入る。公開時は閲覧用のライセンス一式も配布する。
第三者通知の確認範囲、公開時の未解決事項、Python 未導入の環境での検証条件は [Windows バイナリの公開](windows-release.md) を参照する。

## ボイスチェンジャーの検証と配布

Windows x64 で `build_tools/build_voice.cmd` を実行してから `python -m pytest tests/test_voice.py` を実行する。
合成音でピッチ、共鳴帯域、Dry/Wet の整合、ブロック分割、録音と文字起こしの入力を検証する。
診断画面のストリーム統計は、変声中にエンジン名、アルゴリズム遅延（サンプル）、直近の変声処理時間を表示する。
デバイスの往復遅延はループバックで別途測定する。

ビルドは同梱ヘッダーから MSVC x64 で DLL を作成し、両配布形式の DLL とライセンス本文を検査する。
Signalsmith Stretch と Signalsmith Linear は MIT（Expat）で、GPLv3 と組み合わせて配布できる。
Live Subtitle Generator の対応ソースに `native/` とビルドスクリプトを含め、著作権表示と許諾文を保持する。
Python との接続は標準ライブラリの ctypes を使う。
Windows DLL は MSVC の動的ランタイム（MSVCP140、VCRUNTIME140、VCRUNTIME140_1、Universal CRT）を利用する。
Microsoft 製ランタイムを同梱して再配布する場合は、使用する Visual Studio のライセンスと再配布可能ファイルの一覧に従う。 [Microsoft の再配布条件](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) [GNU のライセンス一覧](https://www.gnu.org/licenses/license-list.html#Expat)
