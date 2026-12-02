# Windows バイナリの公開

## 利用者向けの起動手順

1. Windows x64 に Microsoft Edge WebView2 Evergreen Runtime と最新の Microsoft Visual C++ v14 Redistributable（x64）を導入する。 [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) [VC++ ランタイム](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)
2. ZIP はフォルダーごと展開し、`LiveSubtitleGenerator.exe` と `_internal/` を一緒に置く。単一 EXE は書き込み可能なフォルダーに置く。
3. Intel の公式 NuGet を ZIP として展開し、`runtimes/win-x64/native/libiomp5md.dll` を EXE と同じフォルダーに置く。 [Intel OpenMP 2025.3.0.640](https://www.nuget.org/packages/intelopenmp.redist.win/2025.3.0.640)
4. EXE のフォルダーを 64 ビット PowerShell で開き、インストール済みの Microsoft DLL を NumPy が参照する名前でコピーする。VC++ ランタイム更新後はこのコピーも作り直す。

   ```powershell
   Copy-Item -LiteralPath "$env:SystemRoot\System32\msvcp140.dll" -Destination '.\msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll'
   ```

5. EXE を起動する。文字起こしを使う場合は「モデル管理」から Whisper モデルを導入する。NVIDIA GPU を使う場合は対象の CTranslate2 が利用する CUDA ライブラリも導入する。 [文字起こしの使い方](../README.md#文字起こし)

署名なしの EXE は、Windows の設定によって警告や実行制限の対象になる。
ダウンロードしたファイルは同じ Release の `SHA256SUMS.txt` と照合できる。
ライセンスは設定の「アプリケーション情報」と付属の通知 ZIP で読める。

## ビルドと添付資材

[README の配布用コマンド](../README.md#バージョン管理と配布) で Windows x64 の onedir と onefile を作る。
公式の CPython と固定版の公式 wheel を使う。
ビルド情報には実際のコミットと依存パッケージの版が入る。

| Release に添付するもの | 内容 |
| --- | --- |
| `live-subtitle-generator-<version>-windows-x64.zip`、`live-subtitle-generator-<version>-portable.exe` | 展開型と単一 EXE |
| `licenses-<version>.zip` | ビルドが収録したアプリと同梱部品のライセンス、第三者通知 |
| `live-subtitle-generator-<version>-source.zip` | ビルドしたコミットのアプリソース、設定、ビルド手順 |
| 第三者の対応ソースアーカイブ | 下表の対象版、上流パッチ、ビルド入力 |
| `THIRD-PARTY-SOURCES.md`、`SHA256SUMS.txt` | 収録部品とソースアセットの対応、全アセットの SHA-256 |

ZIP と EXE に対応するアプリと第三者のソースを、同じ Release から無償で取得できるようにする。
依存の版を変更したときは通知とソースの対応を更新する。 [GPLv3 第6条](https://www.gnu.org/licenses/gpl-3.0.html#section6)

## ライセンス

アプリは GPL-3.0-or-later を適用する。
MSVC/UCRT、Intel OpenMP、CUDA 用ランタイムは利用者が公式配布元から導入する。
この構成では Intel の無改変再配布許諾と第三者通知の適用範囲を判断して同梱する必要がない。
Microsoft の標準 DLL と NumPy が要求するファイル名の差は、利用者の環境内でコピーして解決する。 [GNU の Visual C++ ランタイムに関する説明](https://www.gnu.org/licenses/gpl-faq.html#WindowsRuntimeAndGPL) [Intel OpenMP の許諾元](https://www.nuget.org/packages/intelopenmp.redist.win/2025.3.0.640)

| 同梱部品 | 通知または対応ソース |
| --- | --- |
| PyAV 19.0.2 と FFmpeg 9.0.2 | PyAV 本体は BSD-3-Clause。FFmpeg の公式 wheel 用ベンダービルド `9.0.2-1` は x264 と x265 をリンクするため、共有ライブラリの組み合わせには GPLv3 を適用する。wheel のライセンス表示は上流の構成パッチにより LGPL を返す。FFmpeg と codec の該当ソース、パッチ、Windows ビルド手順を添付する。静的に組み込まれる lamer もソースとレシピで再結合できるようにする。 [PyAV](https://github.com/PyAV-Org/PyAV/tree/v19.0.2) [ビルドレシピ](https://github.com/PyAV-Org/pyav-ffmpeg/tree/9.0.2-1) |
| Pedalboard 0.9.26 | GPLv3 本文と NOTICE を収録する。アーカイブには上流タグのビルド入力とネイティブ依存のソースを含める。 [Pedalboard](https://github.com/spotify/pedalboard/tree/v0.9.26) |
| pystray 0.19.5 | LGPLv3 の本文と上流ソースを同梱する。改変した pystray をビルド用 venv にインストールし、アプリのソースから `python build_dist.py --mode both --distribution` を実行すれば再結合できる。 [pystray](https://github.com/moses-palmer/pystray/tree/v0.19.5) [LGPLv3 第4条](https://www.gnu.org/licenses/lgpl-3.0.html#section4) |
| CPython、PyInstaller、各 wheel | 上流の許諾文と第三者通知を添付する。PyInstaller は公式ブートローダーの例外条項を適用する。CTranslate2 に含まれる oneDNN 3.1.1 の Apache-2.0 と第三者通知、OpenSSL の Apache-2.0 を収録する。 [CPython](https://www.python.org/downloads/windows/) [PyInstaller](https://pyinstaller.org/en/stable/license.html) [oneDNN](https://github.com/uxlfoundation/oneDNN/tree/v3.1.1) |

Whisper の重みはモデル導入時に取得する。
Silero VAD の ONNX は faster-whisper の一部として収録する。 [モデル導入](../README.md#文字起こし) [Silero VAD](https://github.com/snakers4/silero-vad)

## 公開前に確認すること

1. 両形式が起動し、WebView2、文字起こし、WAV と MP3 録音、ライセンス表示が動くことを確認する。変更していない機能には既存の検証結果を使える。 [検証方法](testing.md)
2. 配布物のライセンスと対応ソースを照合する。認証情報、個人環境のパス、設定、録音、ログが混入していないことを確認する。
3. 影響が重大で実際の利用で発生し得る不具合とセキュリティ問題を解消する。添付資材に利用者向け手順とチェックサムを付ける。

Python と Visual Studio が入っていない既存の Windows x64 が利用できる場合は両形式を試す。
その環境が使えない場合は検証範囲を明記する。
署名、テスト環境の追加、個別 DLL の全数照合は公開条件に含めない。

## 上流更新で対応する項目

CPython 3.14.10 の Windows 公式版には OpenSSL 3.5.9 が含まれる。
3.5.10 の修正対象には AES-SIV や OpenSSL の QUIC 実装などがあり、モデル取得の通常の HTTPS 通信やローカルの文字起こしと録音はこれらの処理を使わない。
Windows 公式版に修正が入った時点で CPython を更新する。 [公式 Windows ランタイム](https://www.python.org/downloads/windows/) [OpenSSL のアドバイザリ](https://www.openssl-library.org/news/vulnerabilities-3.5/)

PyAV に含まれる FFmpeg の既知問題には動画エンコーダーの入力検証がある。
アプリの主な経路は PCM WAV の文字起こしと MP3 録音であり、該当する動画エンコーダーを呼ばない。
修正版を含む公式 PyAV wheel への更新時に、通知と対応ソースも更新する。 [FFmpeg Security](https://ffmpeg.org/security.html) [CVE-2026-125216](https://www.cve.org/CVERecord?id=CVE-2026-125216)
