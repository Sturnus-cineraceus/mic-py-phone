# Windows バイナリの公開

## 利用者向けの起動手順

1. Windows 11 または Windows 10 22H2 の x64 で、GitHub Releases の `live-subtitle-generator-<version>-windows-x64-setup.exe` を実行する。初回セットアップにはインターネット接続が必要。 [GitHub Releases](https://github.com/Sturnus-cineraceus/mic-py-phone/releases)
2. セットアップがランタイムの導入を案内した場合は、案内先の Microsoft 公式インストーラーを実行する。VC++ は最新の **Microsoft Visual C++ v14 Redistributable（x64）** を選ぶ。最低バージョンは `14.50.35719.0`。WebView2 は **Evergreen Bootstrapper** または **Evergreen Standalone Installer（x64）** を選ぶ。再起動を求められた場合は再起動し、Live Subtitle Generator のセットアップを再試行する。 [VC++ ランタイム](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)
3. セットアップが Intel OpenMP 2025.3.0.640 を公式 NuGet から取得し、NumPy 用の DLL を導入済みの VC++ ランタイムから配置する。完了したらスタートメニューから Live Subtitle Generator を起動する。アプリは標準ユーザー権限で動作する。 [Intel OpenMP](https://www.nuget.org/packages/intelopenmp.redist.win/2025.3.0.640)
4. 文字起こしを使う場合は「モデル管理」で Whisper モデルを取得し、演算デバイスに CPU を選ぶ。 [文字起こしの使い方](../README.md#文字起こし)

NVIDIA GPU を使う場合だけ、対応する NVIDIA ドライバー、CUDA Toolkit 12.x（x64）、CUDA 12 用 cuDNN 9（x64）の順に導入する。
NVIDIA の手順に沿って CUDA と cuDNN の `bin` が Windows の `PATH` に入っていることを確認し、アプリを開き直して演算デバイスに CUDA を選ぶ。
CPU での文字起こしには手順 1〜4 で足りる。 [CUDA 12.9 の Windows インストール手順](https://docs.nvidia.com/cuda/archive/12.9.1/cuda-installation-guide-microsoft-windows/index.html) [cuDNN の Windows インストール手順](https://docs.nvidia.com/deeplearning/cudnn/installation/latest/windows.html)

署名なしのセットアップと EXE は、Windows の設定によって警告や実行制限の対象になる。
実行前に GitHub Releases から取得したことを確認し、同じ Release の `SHA256SUMS.txt` と照合する。
起動できない場合は、Microsoft のランタイムを更新し、セットアップを再実行して NumPy 用の DLL も更新する。
Intel OpenMP の取得で失敗した場合は、インターネット接続を確認してセットアップを再試行する。

### 保存先とアンインストール

アプリ本体の標準インストール先は `%LOCALAPPDATA%\Programs\Live Subtitle Generator` で、セットアップ時に別のドライブを含む書き込み可能な場所を選択できる。
再インストールや更新時には前回のインストール先が選択される。
設定、標準のモデル保存先、診断セッション、ログは `%LOCALAPPDATA%\Live Subtitle Generator` に保存する。
録音やモデル、診断セッションには従来どおり任意の保存先を指定できる。
Windows の「インストールされているアプリ」からアンインストールでき、設定やモデル、録音、診断データは更新時とアンインストール時に保持する。

旧 ZIP 版または単一 EXE 版から移行する場合は、両方のアプリを終了し、旧 EXE の隣にある `.pymic_data`、`models`、`sessions` を必要に応じて新しいデータフォルダーにコピーする。
標準以外の場所を指定していた場合は、移行後にアプリで保存先を確認する。

## ビルドと添付資材

[README の配布用コマンド](../README.md#バージョン管理と配布) で Windows x64 の PyInstaller onedir をビルドし、Inno Setup に渡す。
公式の CPython と固定版の公式 wheel を使う。
ビルド情報には実際のコミットと依存パッケージの版が入る。

| Release に添付するもの | 内容 |
| --- | --- |
| `live-subtitle-generator-<version>-windows-x64-setup.exe` | ユーザー単位のセットアップ |
| `licenses-<version>.zip` | ビルドが収録したアプリと同梱部品のライセンス、第三者通知 |
| `live-subtitle-generator-<version>-source.zip` | ビルドしたコミットのアプリソース、設定、ビルド手順 |
| 第三者の対応ソースアーカイブ | 下表の対象版、上流パッチ、ビルド入力 |
| `THIRD-PARTY-SOURCES.md`、`SHA256SUMS.txt` | 収録部品とソースアセットの対応、全アセットの SHA-256 |

セットアップに対応するアプリと第三者のソースを、同じ Release から無償で取得できるようにする。
依存の版を変更したときは通知とソースの対応を更新する。 [GPLv3 第6条](https://www.gnu.org/licenses/gpl-3.0.html#section6)

## ライセンス

アプリは GPL-3.0-or-later を適用する。
MSVC、Intel OpenMP、WebView2 Evergreen Runtime、CUDA 用ランタイムはそれぞれの公式配布元から利用者の端末に導入する。
セットアップは VC++ の `msvcp140.dll`、`msvcp140_1.dll`、`vcruntime140.dll`、`vcruntime140_1.dll` を確認する。
UCRT は Windows の標準機能を利用する。
NumPy の公式 wheel が参照する MSVC DLL のファイル名は、ビルド時に wheel の RECORD から取得する。
セットアップは導入済みの `msvcp140.dll` を端末内でコピーする。 [Microsoft の再配布条件](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) [GNU の Visual C++ ランタイムに関する説明](https://www.gnu.org/licenses/gpl-faq.html#WindowsRuntimeAndGPL)

Intel OpenMP は Intel Simplified Software License が条件付きで無改変再配布を許諾している。
今回の DLL に対する付属の第三者通知の適用範囲に不明点があるため、セットアップは公式 NuGet パッケージを SHA-256 で検証してから、利用者の端末に DLL と Intel のライセンスおよび第三者通知を配置する。 [Intel の公式パッケージ](https://www.nuget.org/packages/intelopenmp.redist.win/2025.3.0.640)

| 同梱部品 | 通知または対応ソース |
| --- | --- |
| PyAV 19.0.2 と FFmpeg 9.0.2 | PyAV 本体は BSD-3-Clause。FFmpeg の公式 wheel 用ベンダービルド `9.0.2-1` は x264 と x265 をリンクするため、共有ライブラリの組み合わせには GPLv3 を適用する。wheel のライセンス表示は上流の構成パッチにより LGPL を返す。FFmpeg と codec の該当ソース、パッチ、Windows ビルド手順を添付する。静的に組み込まれる lamer もソースとレシピで再結合できるようにする。 [PyAV](https://github.com/PyAV-Org/PyAV/tree/v19.0.2) [ビルドレシピ](https://github.com/PyAV-Org/pyav-ffmpeg/tree/9.0.2-1) |
| Pedalboard 0.9.26 | GPLv3 本文と NOTICE を収録する。アーカイブには上流タグのビルド入力とネイティブ依存のソースを含める。 [Pedalboard](https://github.com/spotify/pedalboard/tree/v0.9.26) |
| pystray 0.19.5 | LGPLv3 の本文と上流ソースを提供する。改変した pystray をビルド用 venv にインストールし、アプリのソースから README の配布用コマンドを実行すれば再結合できる。 [pystray](https://github.com/moses-palmer/pystray/tree/v0.19.5) [LGPLv3 第4条](https://www.gnu.org/licenses/lgpl-3.0.html#section4) |
| Inno Setup | 公式のインストーラーエンジンを使用する。ビルドに使用した Inno Setup のライセンスを通知 ZIP とアプリに収録する。 [Inno Setup 6.7.3](https://github.com/jrsoftware/issrc/releases/tag/is-6_7_3) |
| CPython、PyInstaller、各 wheel | 上流の許諾文と第三者通知を添付する。PyInstaller は公式ブートローダーの例外条項を適用する。CTranslate2 に含まれる oneDNN 3.1.1 の Apache-2.0 と第三者通知、OpenSSL の Apache-2.0 を収録する。 [CPython](https://www.python.org/downloads/windows/) [PyInstaller](https://pyinstaller.org/en/stable/license.html) [oneDNN](https://github.com/uxlfoundation/oneDNN/tree/v3.1.1) |

Whisper の重みはモデル導入時に取得する。
Silero VAD の ONNX は faster-whisper の一部として収録する。 [モデル導入](../README.md#文字起こし) [Silero VAD](https://github.com/snakers4/silero-vad)

## 公開前に確認すること

1. セットアップでインストール、再インストール、アンインストールを確認する。WebView2、CPU での文字起こし、WAV と MP3 録音、ライセンス表示を確認する。変更していない機能には既存の検証結果を使える。 [検証方法](testing.md)
2. 配布物のライセンスと対応ソースを照合する。認証情報、個人環境のパス、設定、録音、ログが混入していないことを確認する。
3. 影響が重大で実際の利用で発生し得る不具合とセキュリティ問題を解消する。添付資材に利用者向け手順とチェックサムを付ける。

Python と Visual Studio が入っていない既存の Windows x64 が利用できる場合はセットアップを試す。
その環境が使えない場合は検証範囲を明記する。
署名、テスト環境の追加、個別 DLL の全数照合は公開条件に含めない。

## 上流更新で対応する項目

CPython 3.14.10 の Windows 公式版には OpenSSL 3.5.9 が含まれる。
3.5.10 の修正対象には AES-SIV や OpenSSL の QUIC 実装などがあり、モデル取得の通常の HTTPS 通信やローカルの文字起こしと録音はこれらの処理を使わない。
Windows 公式版に修正が入った時点で CPython を更新する。 [公式 Windows ランタイム](https://www.python.org/downloads/windows/) [OpenSSL のアドバイザリ](https://www.openssl-library.org/news/vulnerabilities-3.5/)

PyAV に含まれる FFmpeg の既知問題には動画エンコーダーの入力検証がある。
アプリの主な経路は PCM WAV の文字起こしと MP3 録音であり、該当する動画エンコーダーを呼ばない。
修正版を含む公式 PyAV wheel への更新時に、通知と対応ソースも更新する。 [FFmpeg Security](https://ffmpeg.org/security.html) [CVE-2026-125216](https://www.cve.org/CVERecord?id=CVE-2026-125216)
