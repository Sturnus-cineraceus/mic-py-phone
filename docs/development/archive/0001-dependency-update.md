> 事後的に整理した過去の記録です。現行仕様や未完了作業の一覧ではありません。

# 依存関係更新記録 0.3.1

調査日: 2026-12-01。PyPI と各プロジェクトの公式リリース情報を確認した。プレリリースは対象外。

主な参照先: [PyPI: NumPy](https://pypi.org/project/numpy/)、[SciPy](https://pypi.org/project/scipy/)、[Pedalboard](https://pypi.org/project/pedalboard/)、[PyInstaller](https://pypi.org/project/pyinstaller/)、[CTranslate2](https://pypi.org/project/ctranslate2/)、[ONNX Runtime](https://pypi.org/project/onnxruntime/)、[PyAV](https://pypi.org/project/av/)、[tokenizers](https://pypi.org/project/tokenizers/)、[webrtcvad-wheels](https://pypi.org/project/webrtcvad-wheels/)。

## 更新した固定バージョン

| パッケージ | 変更前 | 変更後 | 確認したリリース情報 | 主な内容・互換性 |
| --- | ---: | ---: | --- | --- |
| bottle | 0.13.4 | 0.13.5 | 0.13.5、PyPI安定版 | パッチ更新。API変更なし。 |
| cffi | 2.0.0 | 2.1.1 | 2026-08-03 | Python 3.14対応wheelを確認。CFFI 2系を維持。 |
| contourpy | 1.3.3 | 1.4.0 | 安定版 | Matplotlib用の更新。アプリコードから直接利用なし。 |
| fonttools | 4.61.1 | 4.69.1 | 安定版 | Matplotlib推移依存。アプリコードから直接利用なし。 |
| kiwisolver | 1.4.9 | 1.5.1 | 安定版 | Matplotlib推移依存。アプリコードから直接利用なし。 |
| NumPy | 2.4.2 | 2.5.5 | 2026-11-15 | Python 3.14対応。SciPy 1.18.1のNumPy要件範囲と整合。 |
| packaging | 26.0 | 26.4 | 安定版 | メタデータ・ビルド用の更新。 |
| Pedalboard | 0.9.22 | 0.9.26 | 2026-10-07 | Python 3.14 / Windows x64 wheelあり。GPLv3系ライセンスを維持。DSP APIの変更は本アプリで要回帰確認。 |
| Pillow | 12.1.1 | 13.0.0 | 2026-10-16 | メジャー更新。Python 3.14対応版。アプリは主にトレイアイコン用に利用。変更履歴に互換性変更が含まれるため、画像・アイコン経路をテスト対象とした。 |
| pycparser | 3.0 | 3.12 | 安定版 | CFFI推移依存の更新。 |
| PyInstaller | 6.19.0 | 6.22.3 | 2026-09-12 | Python 3.14およびWindowsをサポート。PyInstallerの例外付きGPLv2-or-later条件は従来どおり。 |
| pyinstaller-hooks-contrib | 2026.2 | 2026.10 | 2026-11-10 | PyInstaller用hook更新。 |
| pyparsing | 3.3.2 | 3.3.3 | 安定版 | Matplotlib推移依存。 |
| pywebview | 6.1 | 6.2.1 | 2026-04-15 | Python APIの互換性を維持する6.x更新。Windows WebView2バックエンドは実機確認対象。 |
| SciPy | 1.17.1 | 1.18.1 | 2026-08-21 | Python 3.14 / Windows x64 wheelあり。NumPy 2.5.5との組み合わせ。 |
| setuptools | 82.0.0 | 84.2.1 | 2026-10-20 | ビルドツール更新。wheel tag生成とlimited-API検査の修正を含む。アプリ実行時には使わない。 |
| sounddevice | 0.5.5 | 0.5.6 | 2026-08-17 | Windows x64 wheelあり。PortAudioの実機入出力確認は別途必要。 |
| tqdm | 4.67.3 | 4.70.1 | 安定版 | faster-whisper推移依存と共通の進捗表示パッケージを更新。 |
| typing_extensions | 4.15.0 | 4.16.0 | 安定版 | 型互換用ライブラリ更新。 |
| webrtcvad-wheels | 2.0.14 | 2.0.14.post1 | 2026-10-02 | CPython 3.14 / Windows x64 wheelを確認。WebRTC VAD APIは同じ。 |

## 最新安定版を維持した重点依存

| パッケージ | 固定版 | 調査結果 |
| --- | ---: | --- |
| faster-whisper | 1.2.1 | 2025-10-31公開の最新安定版。更新なし。PyPIの開発状況classifierはBetaだが、プレリリース版ではない。 |
| CTranslate2 | 4.9.1 | 2026-11-22公開の最新安定版。Windows/Python 3.14 wheelあり。CUDA 12.4系、cuDNN 9系を前提とする系列を維持。CUDA 11/cuDNN 8用へは切り替えない。 |
| ONNX Runtime | 1.32.0 | 2026-11-13公開の最新安定版。Python 3.14 / Windows x64 wheelあり。現在のCPU runtimeを維持。CUDA Execution Providerは別パッケージ構成であり、この更新では追加しない。 |
| PyAV (av) | 19.0.2 | 2026-10-21公開版。19.0.0/19.0.1はメモリ破壊報告によりyankされ、19.0.2を維持。 |
| tokenizers | 0.23.3 | 2026-10-09の安定版。1.0.0rc系列はプレリリースのため不採用。 |
| noisereduce | 3.0.3 | PyPIの最新安定版。新しい安定版なし。 |
| pystray | 0.19.5 | PyPI安定版を維持。 |

上表以外の直接固定依存は今回ピンを変更していない。開発用の pytest 9.2.0、Playwright 1.65.2、psutil 7.2.2、Ruff 0.15.4も既存の固定版を維持した。ASRの直接依存はPyPIの安定版確認で現行版と一致した。その他の推移依存は上位ライブラリの制約に従って解決し、直接固定を追加していない。

## 外部ランタイムとライセンス

- FFmpegは9.1 Essentialsを維持した。FFmpeg公式ダウンロードページで9.1が2026-11-20公開の最新安定版であることを確認した。アーカイブURL、SHA-256、ソースrevision固定も維持し、ビルド時にローカルアーカイブのハッシュを検証した。
- プロジェクトはGPL-3.0-or-later。PedalboardはGPLv3系でプロジェクトライセンスと両立する。PyInstallerのブートローダー例外も引き続き適用される。
- PyAV wheelに同梱されるFFmpegライブラリ、Pedalboard/JUCE等の対応ソース・ビルド条件の完全な同梱確認は検証時点では完了していない。既存の注意事項を維持し、公開配布時のソース提供義務が消えるものではない。

## コード変更

依存ライブラリの公開APIに変更はなく、アプリケーションコードの修正は不要だった。ユーザー設定、モデル、セッションの保存形式にも変更なし。

## 検証

作業開始時点で `.venv` は Python 3.14.4、依存パッケージの多くは requirements より新しいバージョンが既に導入されていた。開始時の `pip check` は成功、Ruffは `All checks passed!`、pytestは78件成功（12.18秒）。この環境はrequirementsの更新前版で新規構築したクリーン環境ではない。

| 検査 | 結果 |
| --- | --- |
| Ruff format / lint | `build_tools/check.ps1`: 48ファイル整形済み、Ruff全検査成功。 |
| pytest | `build_tools/check.ps1`: 101 passed, 3 skipped (15.94秒)。 |
| pip check | 更新後に `No broken requirements found`。 |
| 実モジュールimport | NumPy 2.5.5、SciPy 1.18.1、Pedalboard 0.9.26、sounddevice 0.5.6、webrtcvad、webviewのimport成功。 |
| 保存音声によるASR | 保存済み7.64秒発話を更新後にraw/asr/engine経路で再実行。3経路とも更新前保存結果と完全一致: 「また、サイコロに姿を変えることもでき、転がると強力な魔力が発動し、出た目の数だけ死者が出る。」。更新前の同セッション推論時間2.380秒、更新後2.241/2.287/2.253秒（約3.9〜5.8%短縮）。WER用の独立した正解文はない。 |
| 無音・ノイズ・VAD | 更新後、4秒無音で認識0件、低レベル雑音で認識0件、断続信号でも結果なし。VAD区間から連続ASRへのサンプル一致を確認。 |
| 実機音声と処理負荷 | WASAPI入力/出力を用いた短い確認で開始・停止、録音保存、デバイスエラーなし。再測定したモード別のdrop/underflow/overflow/締切超過は全て0。以前の記録では一度だけ約289 msの遅延が出たが、負荷再測定では再現しなかった。 |
| 音声callback比較 | 更新前→更新後の中央値: off 0.467→0.323 ms、録音 0.507→0.277 ms、詳細診断 0.565→0.295 ms。99パーセンタイルは各1.143→1.038、0.887→1.016、1.113→0.981 ms。別時点での短時間計測であり統計的な性能保証ではない。 |
| onedir / onefile | PyInstaller 6.22.3 / hooks 2026.10で両方成功。アーカイブ監査はonedir 1,390項目、onefile 1,389項目。両EXEとも12秒以上プロセスが動作することを確認。 |
| OBS、WebView2 UI、保存セッション再生 | pytestのOBS/API/UIモックは成功。更新後のOBS実アプリ接続、WebView2を介した操作、GUIからのセッション再生は未検証。 |
| GPU推論 | CUDA/cuDNN搭載GPUでの更新後テストは未実施。CPU smallのみ。CUDA 12/cuDNN 9のruntime構成は固定版から維持。 |

ビルドのPyInstallerログには未使用の `pycparser.lextab` / `yacctab` と `scipy.special._cdflib` の任意import警告が出たが、実行ファイルの監査と起動は成功した。ビルド時に `pystray` のGTK補助module内でPython 3.14のSyntaxWarningも出た。Windowsで使用するWinForms/pystray経路のテスト失敗はなかった。
