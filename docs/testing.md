# テストと検証

Windows では README の仮想環境に開発依存を導入し、`.\build_tools\check.ps1` を実行する。Ruff と pytest を実行する。`-Browser` は Chromium を用いたモック API の画面テストを追加する。`-Build` は検査後に配布物をビルドする。通常の自動テストは物理デバイスや実モデルの代替にはならない。

実機確認では、対象の配布物を別ディレクトリで起動し、モデルの明示的な導入、WAV とマイクの認識、入出力と録音、デバイス再取得、トレイとホットキーを変更範囲に応じて確認する。OBS の確認は [接続手順](obs.md)、音声セッションの再実行と品質評価は [診断](transcription-diagnostics.md) を参照する。実施条件、未実施項目と結果を区別する。

録音画面を確認するときは、起動直後に保存ダイアログを開いてキャンセルし、再度開いて録音を開始する。
録音中の表示と経過時間、停止後の WAV 保存、MP3 変換中の開始ボタンを確認する。
トレイまたはホットキーから開始した場合も、メイン画面に状態と経過時間が反映されることを確認する。

## 配布ファイルとライセンス

FFmpeg は Gyan の 9.1 Essentials を SHA-256 で固定した。
この実行ファイルは録音変換用の子プロセスとして使い、同梱した GPLv3 のライセンス本文と、FFmpeg ソースのリビジョンを `licenses/` に収録した。 [配布元リリース](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) [FFmpeg の配布条件](https://ffmpeg.org/legal.html)

PyInstaller はブートローダーと Python ランタイム、pywebview とその Windows バックエンド、音声および認識ライブラリを収録する。
`main.py` からたどれる `pymic` のサブパッケージは静的 import で収集する。
WebRTC VAD のメタデータは専用 hook で、認識依存を含むビルドで使う Silero VAD のデータと CTranslate2 のバイナリはビルドオプションで収集する。
配布検査では `web/` の画面と OBS 字幕資産、`VERSION`、`build-info.json`、`CHANGELOG.md`、ライセンス表記、FFmpeg を確認する。
単一 EXE 版では、同梱リソースを起動時の展開先から参照する。

PyInstaller が収集したファイルをインストール済みパッケージのファイル記録と照合し、該当パッケージの版とライセンスを `THIRD-PARTY.txt` に出力する。
同じパッケージのライセンス本文や NOTICE と、Python ランタイム、PyInstaller ブートローダー、FFmpeg、Signalsmith のライセンスを収録する。
配布版では、設定の「アプリケーション情報」からアプリケーションのライセンス、変更履歴、サードパーティライセンス一覧と個別の通知を開き、内容とウィンドウタイトルの版を確認する。
ソース実行時は、開発環境にインストールされた実行用パッケージと利用できるローカル資材のライセンスを表示する。
単一 EXE 版ではライセンス一式が内部アーカイブに入る。公開時は閲覧用のライセンス一式も配布する。
一般公開前に、FFmpeg の対応ソースとそのビルド構成、PyAV の wheel に入る FFmpeg などのネイティブライブラリの出典とライセンス表記を、公開するバイナリに対して照合する。

### ライセンス変更時の確認と未解決事項

- Pedalboard は GPLv3 で、JUCE、Rubber Band 等を静的に含む。Live Subtitle Generator を GPLv3 で配布する選択肢とは両立するが、実際の wheel に対応するソース、変更、ビルド方法と各ライブラリの通知の収集は未確認。 [Pedalboard](https://github.com/spotify/pedalboard#license)
- FFmpeg の条件は構成に依存する。同梱の Gyan ビルドの GPL 本文は収集するが、固定アーカイブに対応するすべてのソース、外部ライブラリとビルド構成が提供可能かは未確認。 [FFmpeg](https://ffmpeg.org/legal.html)
- PyAV 本体のライセンスだけでは wheel に同梱される FFmpeg や外部ライブラリの条件を確定できない。wheel ごとに構成と対応ソースを確認する必要がある。GPL 構成の wheel に関する指摘もある。 [PyAV の報告](https://github.com/PyAV-Org/PyAV/issues/2270)
- PyInstaller のブートローダーには例外があるが、同梱された他の依存物の条件は別途適用される。 [PyInstaller](https://pyinstaller.org/en/stable/license.html)
- Python パッケージの通知はパッケージのファイル記録に基づいて収集する。wheel 内に静的リンクされたライブラリの通知や対応ソースは、公開前に成果物と照合する。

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
