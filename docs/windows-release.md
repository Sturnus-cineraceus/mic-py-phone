# Windows バイナリの公開

Live Subtitle Generator の Windows x64 版を GitHub Releases で無償配布するための判定基準と手順を示す。
ローカルでのビルド方法は [README](../README.md)、機能の確認方法は [テストと検証](testing.md) を参照する。

**0.6.0 の一般公開は保留。**
録音用 FFmpeg の完全な対応ソース、一部 DLL の再配布条件、Python 未導入の Windows での動作確認が残る。
初回検査で作業環境の絶対パスが見つかった通知領域のキャッシュは、後続のビルドで除外した。

## 判定と検査対象

| 判定 | 基準 |
| --- | --- |
| 確認済み | 記載した事実を成果物、リポジトリのコードまたは対象版の一次資料で確認した。 |
| 対応が必要 | 公開条件を満たすための修正、資材の追加または判断が残っている。 |
| 実機検証が必要 | Python や開発ツール未導入の Windows、音声機器または配布時の Windows ポリシーで確認する。 |
| 未確認 | 版、出典、条件または動作を特定する証拠が揃っていない。 |
| 対応不要 | 記載した配布構成では該当する作業を行う必要がない。 |

初回の検査対象は ASR 込みの 0.6.0、コミット `f3e6e494f3070d9efa9d4935e7abe0d3102ee47c`、CPython 3.14.4 x64、PyInstaller 6.22.3 の成果物。
ZIP の実ファイルと内側の EXE、onefile EXE の CArchive、両方の PYZ、標準ライブラリ ZIP、PE リソースと DLL の import table を調べた。
以下の SHA-256 は検査対象の識別用である。

| ファイル | SHA-256 |
| --- | --- |
| `live-subtitle-generator-0.6.0-windows-x64.zip` | `358531e21a30beb42db38366ed0f548c11f1da4aa9e3590814eb34dfad9bdf98` |
| `live-subtitle-generator-0.6.0-portable.exe` | `5da858b14aab654aa57c7c0c78b2149c90293e6deef8bcbf026bf4ae4b703124` |

両形式でデータとバイナリの相対パスは同じ 1,400 件、PYZ のエントリーは各 2,206 件だった。
同梱ファイルのうち 107 件は DLL、192 件は Python 拡張（Pyd）、1 件は FFmpeg の EXE で、これらにアプリ本体の EXE が加わる。
データとバイナリのバイト列を照合したところ、差分は `base_library.zip` とビルド時刻を含む `build-info.json` にあった。
この文書の版や判定は、公開候補を作り直すたびに候補の実体と照合する。
ファイル名を再検査するときは ZIP の一覧と `pyi-archive_viewer -l -r <exe>` の出力を使う。 [PyInstaller のアーカイブ検査](https://pyinstaller.org/en/stable/advanced-topics.html#using-pyi-archive-viewer)

後続の 0.6.0 開発ビルドは、公式の Windows x64 ランタイムを隔離ディレクトリに展開し、CPython 3.14.10 と PyInstaller 6.22.3 で両形式を生成した。
両方の Python DLL と OpenSSL の `libcrypto-3.dll`、`libssl-3.dll` は、同じ公式ランタイムのバイト列と一致し、同ランタイムの `ssl.OPENSSL_VERSION` は 3.5.9 を返した。
両形式の PyAV と WebView2 SDK の DLL 計 28 本も通知に収録した SHA-256 と一致した。 [Python 3.14.10](https://www.python.org/downloads/release/python-31410/) [Windows ランタイムのマニフェスト](https://www.python.org/ftp/python/3.14.10/windows-3.14.10.json)

## 配布物の監査

| 項目 | 判定 | 証拠と残作業 |
| --- | --- | --- |
| 録音、セッション、ログ、設定、Whisper 重み | 確認済み | 両形式が既存の名前検査を通過した。ZIP と CArchive の名前に該当データは見つからず、モデル形式の例外は faster-whisper の Silero VAD ONNX だった。生成物はバージョン付きの ZIP と EXE を個別に選び、実行時ファイルが置かれる `dist/` 全体の再梱包を避ける。 [名前検査](../build_dist.py) |
| 個人情報と絶対パス | 対応が必要 | 初回の両形式で通知領域の `AUTHORS.cpython-314.pyc` に作業ツリーの絶対パスが残っていた。後続の両形式で展開対象から `__pycache__` と `.pyc` が除かれたことを確認した。初回にユーザープロファイル形式のパスを検出した SciPy の拡張はインストール済み wheel の内容と一致した。公開候補で上流由来かの照合と、PE の CodeView/PDB 参照、アーカイブコメント、コードオブジェクトの検査を行う。 |
| 認証情報 | 未確認 | CArchive、PYZ、標準ライブラリ ZIP を展開し、既知のトークン接頭辞と秘密鍵形式で走査した。FFmpeg では秘密鍵の境界文字列のみが一致し、Pillow では Base64 形式の長い定数内に一致した。SciPy のネイティブ拡張内のトークン様文字列は出典との追加照合が残る。候補値をログや課題に転記せず、汎用の認証情報検査とソース ZIP の検査も行う。 [GitHub Secret Scanning](https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning) |
| 開発用ファイル | 対応が必要 | 初回に検出した `_pytest`、`wheel`、NumPy のテスト用拡張、通知領域の Python キャッシュを後続の梱包から除外した。x64 の標準配布では x86 と ARM64 の補助 DLL の必要性も確認する。 |
| 必須資材の存在 | 確認済み | Python DLL、`pymic_voice.dll`、MSVC/UCRT、FFmpeg、PyAV、CTranslate2、ONNX Runtime、PortAudio、WebView2 ローダー、Web/OBS 資産、アプリと一部の第三者の通知を両形式で確認した。出荷対象の機能による動的ロードと通知の完全性には別の判定が必要。 [ビルド定義](../build_tools/LiveSubtitleGenerator.spec) |
| バージョン | 確認済み | `VERSION` と JSON のアプリ版、PE の ProductVersion は 0.6.0、FileVersion は 0.6.0.0。両方とも同じコミットで `git_dirty=false`、`build_type=development`。onefile の PE の OriginalFilename は `LiveSubtitleGenerator.exe`、公開用の外部ファイル名は `-portable.exe`。両形式のアプリ EXE に Authenticode 証明書テーブルはなかった。 |
| 公開ビルドの識別 | 対応が必要 | `--distribution` はファイル名を付ける。公開候補は `VERSION` に対応する `v<version>` タグを付けたクリーンなコミットから生成し、JSON のコミット、`git_dirty=false` と `build_type=release`、PE、ファイル名、設定画面の版を照合する。 [ビルド情報](../pymic/version.py) |
| 既知の脆弱性と配布元 | 対応が必要 | 梱包修正後の 0.6.0 の `build-info.json` にある Python パッケージ 41 件を版ごとに PyPI に照会し、該当する公開アドバイザリは返らなかった。公開候補の依存一覧で照会を繰り返し、FFmpeg、OpenSSL、ネイティブ codec、WebView2 の上流アドバイザリも確認する。 [PyPI の脆弱性データ](https://docs.pypi.org/api/json/) [FFmpeg Security](https://ffmpeg.org/security.html) |
| OpenSSL ランタイム | 確認済み | 初回の OpenSSL 3.0.19 に対し、後続の両形式に CPython 3.14.10 の OpenSSL 3.5.9 を収録した。実際の公開ビルドでも配布物に入った DLL の版と出典を照合する。 [Python 3.14.8 の更新記録](https://www.python.org/downloads/release/python-3148/) [OpenSSL 3.0 のリリースノート](https://www.openssl-library.org/news/openssl-3.0-notes/) |
| デフォルトの待受 | 確認済み | OBS 字幕の HTTP サーバーは `127.0.0.1` に bind し、Host を確認する。クリーン環境でも接続先と意図しない外部通信の有無を観察する。 [OBS サーバー](../pymic/obs.py) |

## 依存の範囲

宣言済みの依存は [基本とビルド](../requirements.txt)、[ASR](../requirements-asr.txt)、[開発](../requirements-dev.txt) にある。
アプリが直接 import する主要なライブラリは numpy、scipy、sounddevice、pedalboard、pywebview、pystray、Pillow、webrtcvad-wheels、faster-whisper、オプション経路の noisereduce。
後続の `Requires-Dist` には次の経路がある。

- faster-whisper → ctranslate2、av、onnxruntime、tokenizers、huggingface-hub、tqdm。ctranslate2 → numpy、PyYAML。onnxruntime → flatbuffers、numpy、packaging、protobuf。tokenizers → huggingface-hub。
- huggingface-hub → click、filelock、fsspec、hf-xet、httpx2、packaging、PyYAML、tqdm、typing-extensions。httpx2 → anyio、httpcore2、idna、truststore。httpcore2 → h11、truststore。anyio → idna、typing-extensions。Windows の tqdm → colorama。
- pywebview → pythonnet、proxy-tools、bottle、typing-extensions。pythonnet → clr-loader → cffi → pycparser。sounddevice → cffi。pystray → Pillow、six。scipy と pedalboard → numpy。
- noisereduce → scipy、matplotlib、numpy、tqdm、joblib。matplotlib → contourpy、cycler、fonttools、kiwisolver、numpy、packaging、Pillow、pyparsing、python-dateutil。python-dateutil → six。contourpy → numpy。
- PyInstaller → altgraph、packaging、pefile、pyinstaller-hooks-contrib、pywin32-ctypes、setuptools。開発用 pytest → colorama、iniconfig、packaging、pluggy、Pygments、Playwright → greenlet。wheel → packaging。Ruff は開発時の静的検査に使う。

これらは Windows x64 / Python 3.14 の通常の依存宣言で、実際の収録範囲は [Python パッケージ一覧](#実収録の-python-パッケージ) を参照する。
例えば `hf_xet` と `matplotlib` は spec の除外対象で、当該候補の PYZ に noisereduce は見つからなかった。
ONNX Runtime の `flatbuffers` と `protobuf` はインストールされているが候補の収録一覧にはなく、必要な機能が動くかは実機で確認する。
開発環境に入っていた pywin32 312 と、pytest 9.2.0、psutil 7.2.2 などは収録側に現れる。
特に pywin32 は三つの requirements ファイルの固定対象外なので、配布専用の環境で実収録とバージョンを確定する。

## ネイティブ部品の配布条件

### GPL-3.0-or-later との関係

アプリには GPL-3.0-or-later を適用する。
MIT、BSD-2/3-Clause、現行 PSF、Apache-2.0 などは、各著作権表示と許諾文を保持し、Apache-2.0 の NOTICE など固有条件を満たせば GPLv3 との組み合わせに使える。
GPLv2-or-later は GPLv3 を選択でき、GPLv2-only は追加許諾などがなければ GPLv3 と組み合わせられない。
GPLv3-only の部品を含む結合物の配布には GPLv3 を用い、アプリ自身のソースに対する or-later 許諾は保持する。
MPL-2.0 はファイル単位の条件と二次ライセンスへの非互換指定の有無を確認する。
LGPL は対象コンポーネントの版と利用形態に従い、ソース、通知、差し替えまたは再結合に必要な手段を用意する。
とりわけ pystray 0.19.5 は PYZ 内に入り、フォルダー型の配布でも Python モジュールを単純に上書きできるとは限らないため、LGPLv3 第4条の適用または GPLv3 で配布できる根拠を確定する。 [アプリの許諾](../LICENSE) [GNU のライセンス分類](https://www.gnu.org/licenses/license-list.html) [LGPLv3](https://www.gnu.org/licenses/lgpl-3.0.html)

### 録音用 FFmpeg 9.1 Essentials

**確認済み。** Gyan の配布 ZIP は [固定ハッシュ](../build_tools/fetch_ffmpeg.py) と一致し、そこから取り出した `ffmpeg.exe` と GPLv3 本文は両成果物の収録物とバイト単位で一致した。
配布元は FFmpeg `74e4393595` を示し、バイナリは GCC 16.2.0 (MSYS2 Rev6)、GPL version 3 or later と報告する。
本体からは録音変換用の子プロセスとして呼び出す。
以下は実ファイルの `-version` による構成である。 [Gyan 9.1](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) [FFmpeg のソース](https://github.com/FFmpeg/FFmpeg/tree/74e4393595) [録音処理](../pymic/recording.py)

```text
--enable-gpl --enable-version3 --enable-static --disable-w32threads
--disable-autodetect --enable-cairo --enable-fontconfig --enable-iconv
--enable-gnutls --enable-libxml2 --enable-gmp --enable-bzlib --enable-lzma
--enable-zlib --enable-libcurl --enable-libsrt --enable-libssh --enable-libzmq
--enable-avisynth --enable-sdl2 --enable-vapoursynth --enable-libwebp
--enable-libx264 --enable-libx265 --enable-libxvid --enable-libaom
--enable-libopenjpeg --enable-libvpx --enable-mediafoundation --enable-libass
--enable-libfreetype --enable-libfribidi --enable-libharfbuzz --enable-libvidstab
--enable-libvmaf --enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid
--enable-dxva2 --enable-d3d11va --enable-d3d12va --enable-ffnvcodec
--enable-libvpl --enable-nvdec --enable-nvenc --enable-vaapi --enable-openal
--enable-libgme --enable-libopenmpt --enable-libopencore-amrwb
--enable-libmp3lame --enable-libtheora --enable-libvo-amrwbenc --enable-libgsm
--enable-libopencore-amrnb --enable-libopus --enable-libspeex
--enable-libvorbis --enable-librubberband
```

**対応が必要。** `--enable-nonfree` は出力に現れず、FFmpeg DLL への PE import もない。
外部ライブラリに関しては上の構成から、x264、x265、Xvid、Rubber Band などの GPL 系、GnuTLS、GMP、LAME などのライブラリ、ハードウェア用ヘッダーまたは SDK を識別できる。
固定 ZIP の `README.txt` に外部ライブラリの版が 38 件記載されている。
合成映像を1フレーム符号化した結果、x264 は core 165、r3223、`0480cb0`、x265 は `4.3+107-0aa41217` と確認した。
FFmpeg 本体の指定コミットと、x264 の `0480cb0`、x265 の `0aa41217` のソースアーカイブを取得した。
静的にリンクした下位依存、個別通知、Gyan/MSYS2 の変更とビルドレシピは未確認である。 [x265 の該当コミット](https://github.com/Multicorewareinc/x265/commit/0aa41217)
ZIP の記載とビルドオプションを起点に、各フラグをソースまたは Windows 提供物に対応付ける。
FFmpeg 本体のコミットと GPL 本文だけではこの静的ビルドの対応ソースは揃わない。
codec の特許については配布対象地域と方式に応じた確認が残る。 [Gyan のライブラリ一覧](https://www.gyan.dev/ffmpeg/builds/#libraries) [FFmpeg の配布条件と特許](https://ffmpeg.org/legal.html) [MSYS2 パッケージのソース](https://github.com/msys2/MINGW-packages)

| 入力の調査範囲 | 現行上流の許諾と出典の手掛かり |
| --- | --- |
| GPL 系 | x264、x265、Xvid、Rubber Band、vid.stab。正確な版で GPL の選択と or-later 許諾を確認する。AviSynth はリンクする実体か、ビルド用ヘッダーと実行時の外部 DLL かを確かめる。 [当該 FFmpeg ソースのライセンス分類](https://github.com/FFmpeg/FFmpeg/blob/74e4393595/LICENSE.md) [AviSynth+](https://github.com/AviSynth/AviSynthPlus) |
| 音声と映像 codec | LAME、OpenCORE AMR、vo-amrwbenc、Game Music Emu、libopenmpt、GSM、aom、OpenJPEG、VPX、WebP、Opus、Speex、Vorbis、Theora、VMAF。LGPL、Apache-2.0、BSD 系、特許許諾付きなどが混在する。 [Gyan のライブラリからのリンク集](https://www.gyan.dev/ffmpeg/builds/#libraries) [FFmpeg の外部ライブラリ文書](https://github.com/FFmpeg/FFmpeg/blob/74e4393595/doc/general_contents.texi) |
| 描画、文字、入出力 | Cairo、Fontconfig、iconv、libxml2、libass、FreeType、FriBidi、HarfBuzz、zimg、SDL2、OpenAL、VapourSynth。FreeType など選択可能な許諾がある部品は実際に採用した条件を記録する。 [Gyan のライブラリとリンク集](https://www.gyan.dev/ffmpeg/builds/#libraries) [FreeType の許諾](https://freetype.org/license.html) |
| 通信、暗号、圧縮 | GnuTLS、GMP、curl、SRT、libssh、ZeroMQ、bzip2、XZ、zlib。下位依存と TLS バックエンドもリンクマップに照合する。 [GnuTLS](https://www.gnutls.org/), [GMP](https://gmplib.org/), [curl](https://curl.se/docs/copyright.html), [SRT](https://github.com/Haivision/srt), [libssh](https://www.libssh.org/), [ZeroMQ](https://github.com/zeromq/libzmq), [bzip2](https://sourceware.org/bzip2/), [XZ](https://tukaani.org/xz/), [zlib](https://zlib.net/) |
| ハードウェア連携 | AMF、CUDA/NVENC/NVDEC、VA-API、oneVPL、DirectX、Media Foundation。利用したヘッダーの通知と、OS のインターフェースまたは利用者が導入するドライバーの範囲を確認する。 [AMF](https://github.com/GPUOpen-LibrariesAndSDKs/AMF) [nv-codec-headers](https://github.com/FFmpeg/nv-codec-headers) [libva](https://github.com/intel/libva) [libvpl](https://github.com/intel/libvpl) |

### PyAV 19.0.2 と共有版 FFmpeg

**確認済み。** 0.6.0 の梱包修正後に再生成した onedir と onefile の PyAV 拡張 50 本と共有 DLL 23 本は、PyPI の `av-19.0.2-cp312-abi3-win_amd64.whl` とバイト単位で一致した。
wheel の SHA-256 は `3ce5a1d7b916d13c16ac58f1756f0fee4af2d53f02bc1403e18550b50d375a22` で、PyPI と GitHub Release の公表値に一致する。
Python バインディングには BSD-3-Clause の通知が収録されている。 [PyPI](https://pypi.org/project/av/19.0.2/#av-19.0.2-cp312-abi3-win_amd64.whl) [GitHub Release](https://github.com/PyAV-Org/PyAV/releases/tag/v19.0.2)

PyAV 19.0.2 の取得設定は FFmpeg ベンダービルド `9.0.2-1` を指定する。
Windows x64 アーカイブの SHA-256 は `add88a2e31f63be16f4ba671862770f7f9313de2f8d2967b1eade4c18bf4b093`。
wheel 内の DLL 23 本すべてで、元のアーカイブの DLL と PE のコードセクションが一致した。
8 本はファイル全体が一致し、残る 15 本を含め import 名は delvewheel のサフィックスを除いた状態で一致した。
wheel の `DELVEWHEEL` 記録は 1.13.2 による DLL の取り込みを示す。 [PyAV の取得設定](https://github.com/PyAV-Org/PyAV/blob/v19.0.2/scripts/ffmpeg-latest.json) [ベンダーの配布元](https://github.com/PyAV-Org/pyav-ffmpeg/releases/tag/9.0.2-1)

成果物の FFmpeg 9.0.2 は `--enable-version3 --enable-libx264 --enable-libx265` を有効にしており、`avutil_license()` は `LGPL version 3 or later` を返す。
ベンダーの `ffmpeg.patch` は `configure` 内で x264 と x265 を GPL 用リストから version3 用リストへ移し、`--enable-gpl` を指定せずにリンクできるようにしている。
このパッチが変更するのは FFmpeg の構成チェックである。
両 codec の該当ソースのヘッダーには GPLv2-or-later が明記されている。
上流の議論では商用許諾の選択肢も挙げられているが、この wheel を再配布する際に使える具体的な許諾文は確認できない。 [ベンダーのパッチ](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/patches/ffmpeg.patch) [FFmpeg 9.0.2 のライセンス説明](https://github.com/FFmpeg/FFmpeg/blob/n9.0.2/LICENSE.md) [PyAV の上流議論](https://github.com/PyAV-Org/PyAV/issues/2270)

| 成果物にある DLL または検出した組み込み | 実体で観測した版 | 上流の許諾とソース取得先 |
| --- | --- | --- |
| avcodec、avdevice、avfilter、avformat、avutil、swresample、swscale | FFmpeg 9.0.2。ABI 63.1.102、63.1.102、12.1.102、63.1.102、61.1.102、7.1.102、10.1.102 | [FFmpeg n9.0.2 のソース](https://github.com/FFmpeg/FFmpeg/tree/n9.0.2) [該当するベンダーのビルド](https://github.com/PyAV-Org/pyav-ffmpeg/tree/9.0.2-1) |
| libx264、libx265 | x264 core 165、ソース `b35605ace3ddf7c1a5d67a2eb553f034aef41d55`。x265 ソース 4.3、ABI 217、実行時表示 `4.3+1-e9b8812`。 | 両ソースのヘッダーで GPL-2.0-or-later を確認。x265 にはベンダーのパッチがある。 [入力とハッシュ](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/scripts/pkg.py) [x265 パッチ](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/patches/x265.patch) |
| libdav1d、libopus、libvpx | 1.5.4、1.6.1、1.17.0 | BSD 系。libvpx の特許許諾文も確認する。 [dav1d](https://code.videolan.org/videolan/dav1d) [Opus](https://github.com/xiph/opus) [libvpx](https://chromium.googlesource.com/webm/libvpx/) |
| libSvtAv1Enc、libvmaf、libvpl | SVT-AV1 4.2.0、VMAF のソース 3.2.1 と実行時表示 3.2.0、libvpl のソース 2.16.0 | 順に BSD-3-Clause と AOM 特許許諾、BSD-2-Clause-Patent、MIT。VMAF の表示値は当該ビルドログにも現れる。 [入力とハッシュ](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/scripts/pkg.py) [ビルド記録](https://github.com/PyAV-Org/pyav-ffmpeg/actions/runs/35461333227/job/105945672070) |
| libwebp、libwebpmux、libsharpyuv | 1.6.0、1.6.0、0.4.2 | BSD 系。特許許諾文も確認する。 [libwebp](https://chromium.googlesource.com/webm/libwebp/) |
| libiconv、zlib | MSYS2 の libiconv 1.19-1、zlib 1.3.2-2 | libiconv ライブラリは LGPL、zlib は Zlib。 [MSYS2 のソース配布](https://repo.msys2.org/mingw/sources/) |
| libgcc_s_seh、libstdc++、libwinpthread | MSYS2 の gcc-libs 16.1.0-5、libwinpthread 14.0.0.r92.g818fa6510-1 | GCC の許諾とランタイム例外、MinGW-w64 の含有コードの通知を保持する。 [GCC 例外](https://www.gnu.org/licenses/gcc-exception-3.1.html) [MSYS2 のソース配布](https://repo.msys2.org/mingw/sources/) |
| avcodec 内の MP3 エンコーダー | ベンダーは LAME 派生の lamer 3.101.0 をビルドして静的に組み込む。 | 同版の LICENSE は LGPLv2.1。 [lamer 3.101.0](https://github.com/basswood-io/lamer/tree/v3.101.0) [ベンダーのビルドコード](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/scripts/cibuildpkg.py) |

**対応が必要。** 現行 wheel は GPLv3 の条件で採用する候補とする。
x264 と x265 の GPLv2-or-later から GPLv3 を選ぶことができる。
梱包処理で `av.libs` の DLL 23 本のハッシュを照合し、GPLv3 本文と各部品の通知を `licenses/av-native/` に収録するようにした。
公開時はソース一式を Release に添付し、LGPL の適用が残る部品について差し替えまたは再結合の条件を扱う。 [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html) [GNU のライセンス分類](https://www.gnu.org/licenses/license-list.html)

| 添付する資材 | 確認済みの入力と残る検証 |
| --- | --- |
| PyAV 本体と wheel の作成手順 | 19.0.2 sdist から CPython 3.14 x64、setuptools 84.2.1、Cython 3.3.2 と MSVC を使って `setup.py --ffmpeg-dir=<vendor> bdist_wheel` でビルドした。vendor は照合済みの `9.0.2-1` Windows x64 開発アーカイブ。delvewheel 1.13.2 で DLL を収録し、隔離 venv にインストールして合成 WAV のデコードを確認した。公開 wheel の `cp312-abi3` ビルドと FFmpeg DLL 自体のソースからの再ビルドは未実施。 [PyAV ソース](https://github.com/PyAV-Org/PyAV/tree/v19.0.2) [delvewheel 1.13.2](https://pypi.org/project/delvewheel/1.13.2/#files) |
| FFmpeg と codec のソース、パッチ、レシピ | `9.0.2-1` のビルドで使った `deps` を取得した。ジョブのログに現れる Windows x64 の入力 14 件（libpng 1.6.58、NVENC および AMF のヘッダーを含む）が `pkg.py` の SHA-256 と一致した。該当版の FFmpeg、x265、VPX、AMF などのパッチと Windows ビルドレシピを取得した。Actions の保存期間があるため、公開するソースは Release に保管する。 [ビルド実行](https://github.com/PyAV-Org/pyav-ffmpeg/actions/runs/35461333227) [対応するソースとパッチ](https://github.com/PyAV-Org/pyav-ffmpeg/tree/9.0.2-1) |
| MSYS2 の対応ソースと通知 | 同版の公式パッケージについて、gcc-libs の 2 本、libiconv、libwinpthread、zlib の DLL 計 5 本の PE コードセクションがベンダー版と一致した。対応する 4 パッケージのソース、MinGW-w64 CRT とヘッダー `14.0.0.r92.g818fa6510-1` のソース、`PKGBUILD` と公式パッケージの通知を取得した。 [Windows ビルドログ](https://github.com/PyAV-Org/pyav-ffmpeg/actions/runs/35461333227/job/105945672070) [MSYS2 ソース一覧](https://repo.msys2.org/mingw/sources/) |
| DLL に対応する通知とソース案内 | FFmpeg と両 codec の GPL 本文、各外部ライブラリの著作権、許諾、該当する特許許諾やランタイム例外、部品別のソースへの対応表を `licenses/` と Release に添付する。録音用 FFmpeg 9.1 の通知とは個別に記載する。 |

### Pedalboard 0.9.26

**確認済み。** 両形式に `pedalboard_native` の拡張と GPLv3 本文、NOTICE が入る。
拡張の PE import に JUCE、VST3、Rubber Band、LAME、GSM の個別 DLL は現れない。
NOTICE は JUCE と VST3 SDK を GPLv3 と記載し、テスト向け AnalogTapeModel の出典も記載する。
Windows x64 / CPython 3.14 wheel の SHA-256 は `64862c6bddc46a853280dc0375ca92460cb3644ac11b203ec403e8a49df7fedb`。
PyPI とリリース用 Windows ビルドログの値が一致し、wheel と Python 3.14.10 で生成した onedir にある拡張も一致した。
ソースはリリースコミット `05e8f0b3c4851e77485d7e842dc0355b44106471`。
当該ツリーが指定する JUCE、LAME、libgsm、pybind11、Rubber Band の5サブモジュールも固定コミットのアーカイブを取得した。 [PyPI](https://pypi.org/project/pedalboard/0.9.26/#files) [Windows ビルドログ](https://github.com/spotify/pedalboard/actions/runs/37677224829/job/113015680816) [リリースソース](https://github.com/spotify/pedalboard/tree/05e8f0b3c4851e77485d7e842dc0355b44106471)

**対応が必要。** 静的リンクの通知には、JUCE と内包の VST3 SDK（GPLv3 選択）、Rubber Band（GPLv2-or-later 選択）、LAME と mpglib（上流 Pedalboard は LGPL から GPLv3 を選択）、libgsm（ISC）、dr_wav、pybind11（BSD-3-Clause）を照合する。
当該 Windows ビルドログで、Rubber Band、LAME、dr_wav のソースがコンパイルされ、`vendors/fftw3` 配下のソースがコンパイル一覧に現れないことを確認した。
テスト資材の混入有無と個別通知を配布候補の実体に照合する。
GPLv3 の選択自体はアプリの許諾と両立する。
上流の Windows wheel は Visual Studio 18 2026 と MSVC 19.51 で作られた。
取得したソースを展開したツリーでローカルの MSVC 19.34 を使うと、JUCE の `Oversampling` のオーバーロードを解決できずに停止したため、上流と同じツールチェーンでの再試行が残る。 [Pedalboard のライセンス](https://github.com/spotify/pedalboard#license) [リリースの CMake](https://github.com/spotify/pedalboard/blob/05e8f0b/CMakeLists.txt) [Windows ビルドログ](https://github.com/spotify/pedalboard/actions/runs/37677224829/job/113015680816)

### その他のネイティブ部品

| 部品 | 判定と観測 | 配布条件と参照先 |
| --- | --- | --- |
| CPython 3.14.4 と標準ライブラリ | 確認済み。python314.dll、python3.dll、標準ライブラリと Python-LICENSE を収録。 | PSF の許諾文、著作権表示と適用される履歴上の許諾を保持する。改変版の配布では PSF ライセンス所定の変更要約を添える。 [CPython 3.14.4 LICENSE](https://github.com/python/cpython/blob/v3.14.4/LICENSE) |
| CPython に付随する部品 | 対応が必要。OpenSSL 3.0.19、SQLite 3.50.4、Tcl/Tk 8.6.15、libffi ABI 8、zlib 1.3.1 の DLL を確認。 | Apache-2.0、パブリックドメイン、Tcl/Tk の許諾、libffi の MIT 系許諾、Zlib を実体と照合し、Python の通知がどこまでカバーするかを明示する。libffi の実版と標準ライブラリに内包する bzip2、xz などの構成は未確認。 [CPython の Windows 外部依存](https://github.com/python/cpython/blob/v3.14.4/PCbuild/get_externals.bat) [OpenSSL 3.0.19](https://github.com/openssl/openssl/tree/openssl-3.0.19) [Tcl/Tk](https://www.tcl-lang.org/software/tcltk/) |
| PyInstaller 6.22.3 | 確認済み。ブートローダー、ローダーと runtime hooks、COPYING.txt を収録。 | GPLv2-or-later のブートローダー例外により、組み込みに起因するアプリへの制限は追加されない。runtime hooks は Apache-2.0。ブートローダーの改変または単体配布時には別途条件を確認する。 [対象版のライセンス](https://pyinstaller.org/en/v6.22.3/license.html) [ソース](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3) |
| Signalsmith | 確認済み。Stretch 1.3.2 と Linear 0.6.6 のヘッダーを使う `pymic_voice.dll` と両 MIT 本文を収録。 | MIT の文面を保持し、アプリの対応ソースに `native/` とビルドスクリプトを含める。 [Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch/tree/88061fd4eda56a2353c5d65c74aa3f4ccf76f9da) [Linear](https://github.com/Signalsmith-Audio/linear/tree/7bb1c8f36794d6980080ce817c91f8da8fe56a66) [ビルドスクリプト](../build_tools/build_voice.cmd) |
| Microsoft VC/UCRT | 対応が必要。`/MD` でビルドした音声 DLL は MSVCP140、VCRUNTIME140、VCRUNTIME140_1、UCRT を import。両成果物にこれらと API セット DLL がある。MSVCP140 系に 14.51.36247.0 と 14.51.36231.0、ucrtbase.dll に 10.0.26100.4654 を確認。 | 各 DLL の取得元と Visual Studio/Windows SDK の REDIST リストを照合する。Microsoft はライセンスに基づく再配布対象を指定する。GPLv3 の System Libraries 該当性と Microsoft の同梱許諾は別々に確認する。 app-local 同梱と Microsoft 公式 Redistributable を前提にする方法を比較する。 [Microsoft の条件](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) [Universal CRT](https://learn.microsoft.com/cpp/windows/universal-crt-deployment) |
| CTranslate2 4.9.1 | 対応が必要。cuDNN 9.10.2.21、Intel OpenMP 5.0.20250910 を同梱。タグの Windows レシピは Intel oneAPI 2025.3、静的 oneDNN 3.1.1、CUDA 動的ロード、`WITH_CUDNN=OFF` を指定する一方、cuDNN DLL をコピーする。 | 本体は MIT、oneDNN は Apache-2.0。隔離 venv では配布物の CTranslate2 から cuDNN DLL を外して Whisper base を CPU/int8 で読み込み、合成無音を認識処理できた。GPU と配布物全体での除外検証が残る。同梱を続ける場合の NVIDIA と Intel の再配布条件も未確定。 [4.9.1 の Windows レシピ](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/python/tools/prepare_build_environment_windows.sh) [cuDNN の許諾](https://docs.nvidia.com/cudnn/latest/reference/eula/) [Intel の許諾](https://www.intel.com/content/www/us/en/developer/articles/license/end-user-license-agreement.html) |
| ONNX Runtime 1.32.0 | 対応が必要。ネイティブ DLL と共用 provider DLL を収録。`onnxruntime.dll` は 1.32.0.20261112.6.fab30a4。 | wheel 内の `onnxruntime/LICENSE` と `ThirdPartyNotices.txt` が通知収集の対象外。CPU wheel の全構成と通知を照合する。 [上流の版とソース](https://github.com/microsoft/onnxruntime/tree/v1.32.0) |
| PortAudio と ASIO | 対応が必要。x86、x64、ARM64 の通常版と ASIO 版の DLL 6 本が、sounddevice 0.5.6 のサブモジュール `bf2681cd2c6c88c2ad83341049b2420d805d5353` とバイト単位で一致した。ビルド定義は PortAudio v19.7.0 を指定する。 | PortAudio は MIT。ASIO SDK はビルド定義が版やハッシュを固定せずに取得しており、実際の版と適用許諾は未確認。現行 SDK には GPLv3 選択肢がある。該当 SDK の通知とソースを確定する。 [sounddevice 0.5.6](https://github.com/spatialaudio/python-sounddevice/tree/0.5.6) [該当ビルド定義](https://github.com/spatialaudio/portaudio-binaries/blob/bf2681cd2c6c88c2ad83341049b2420d805d5353/.github/workflows/build-libs.yml) [Steinberg の許諾](https://github.com/audiosdk/asio/blob/main/LICENSE.txt) |
| pywebview と CLR | WebView2 SDK 1.0.3856.49 の DLL 5 本を公式 NuGet と照合し、SDK の BSD 3-Clause 本文と `NOTICE.txt` を両形式に収録した。WebBrowserInterop、ClrLoader、Python.Runtime も入る。 | SDK の通知収録は確認済み。Evergreen Runtime 本体は収録されていないため、受領者に Evergreen Runtime と OS の CLR の前提を案内し、クリーンな Windows で確認する。 [該当 WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49) [Microsoft の配布手順](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution) |
| NumPy、SciPy、Pillow、WebRTC VAD、tokenizers | 対応が必要。OpenBLAS DLL を NumPy/SciPy がそれぞれ持ち、Pillow は AVIF、WebP 等の拡張、VAD と tokenizers はネイティブ拡張を持つ。 | NumPy/SciPy の OpenBLAS、LAPACK、GCC 例外、各 wheel の静的成分、Pillow の codec とフォントライブラリ、WebRTC 由来の通知、tokenizers の Rust crate とその許諾を照合する。内包部品の厳密な版は未確認。 [OpenBLAS](https://github.com/OpenMathLib/OpenBLAS) [Pillow](https://github.com/python-pillow/Pillow) [WebRTC VAD wheel](https://github.com/daanzu/py-webrtcvad-wheels) [tokenizers](https://github.com/huggingface/tokenizers) |

上流のソースリンクは入手先の候補も含む。
公開候補のファイルハッシュから到達できる厳密なタグまたはコミット、パッチとコンパイル構成を部品ごとに記録してから配布の可否を確定する。

## Whisper と Silero VAD の資材

**確認済み。** Whisper の base、small、large-v3-turbo は配布物に入らず、利用者がモデル導入を実行したときに Hugging Face から固定リビジョンのファイルを取得する。
取得時にサイズと、ファイルに応じて SHA-256 または Git blob SHA-1 を検証し、アプリ配置先の `models/` に保存する。
固定リビジョンの各モデルカードと OpenAI の元モデルは MIT と記載している。 [取得実装](../pymic/transcription/model_manager.py) [base](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66) [small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) [large-v3-turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/tree/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf) [OpenAI Whisper](https://github.com/openai/whisper#license)

**対応不要。** 上記の取得方式では本プロジェクトの Release に Whisper 重みを再収録する必要はない。
将来重みを添付する場合は、変換元と変換済みの版、付属 tokenizer と設定ファイルの条件を照合し、MIT の著作権表示と許諾文を含める。

**対応が必要。** 両形式にある `faster_whisper/assets/silero_vad_v6.onnx` は Whisper 重みとは別の配布資材である。
faster-whisper 1.2.1 の同名資材を起点に Silero 上流のエクスポート元とハッシュを照合し、MIT の著作権表示と許諾文を集約する。 [faster-whisper 1.2.1](https://github.com/SYSTRAN/faster-whisper/tree/v1.2.1) [Silero VAD のソースと許諾](https://github.com/snakers4/silero-vad)

## 通知と対応ソース

**確認済み。** ビルドは Analysis の入力ファイルをインストール記録と照合し、配布パッケージの名前と版、`.dist-info` 配下の通知を集める。
調査対象の 0.6.0 成果物では CTranslate2、ONNX Runtime、tokenizers の通知が不足していた。
後続の梱包処理では Python のソースとキャッシュを通知から除き、ONNX Runtime の wheel 内の通知を収集する。
CTranslate2 と tokenizers は wheel の通知が得られない場合に、版が一致する上流 LICENSE を収録する。
これらの LICENSE は Python パッケージ本体の許諾を示す。 [通知の収集コード](../pymic/about.py) [配布スクリプト](../build_dist.py) [CTranslate2 4.9.1](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/LICENSE) [tokenizers 0.23.3](https://github.com/huggingface/tokenizers/blob/v0.23.3/LICENSE)

**対応が必要。** `THIRD-PARTY.txt` には、既知のネイティブ部品の独立した版や許諾が欠け、一部の Python パッケージはライセンス欄に説明文やプレースホルダーが入る。
後続の梱包処理は PyAV のネイティブ部品と WebView2 SDK の DLL をハッシュで照合し、通知を収録する。
NumPy の OpenBLAS 向け通知、PortAudio/ASIO、MSVC/UCRT と NVIDIA/Intel の条件、Silero VAD、ほかの静的リンク成分は引き続き成果物に対応付ける。
適用ライセンスを確認した通知表と配布物の差分があれば公開を止める。

GPLv3 第1条と第6条(d)を基準に、**対応ソース**を同じ Release から無償で取得できる形にする。
ファイルごとにバイナリ名、版、ハッシュ、構成、選択した許諾、ビルド元のリビジョン、ソースアセット名を記載する。
各ソースアセットには改変に用いる形式のソースに加え、適用パッチ、含まれるサブモジュール、ビルドとインストールの制御スクリプト、構成情報、依存入力、必要なライセンスを含める。
個別ライセンスに再リンクや差し替えの義務があれば、その情報とファイルも添付する。
第6条(d)の下で別サーバーを使う場合は、バイナリの掲載箇所の近くで場所を示し、等価なアクセスを維持する。
上流リンクは出典として記載し、必要な資材は Release に保持する。 [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html) [FFmpeg の配布条件](https://ffmpeg.org/legal.html)

## GitHub Releases の構成

| 推奨アセット | 内容 |
| --- | --- |
| `live-subtitle-generator-<version>-windows-x64.zip` | 標準配布。onedir の EXE と `_internal/` を一緒に展開する。 |
| `live-subtitle-generator-<version>-portable.exe` | 任意の単一 EXE 版。実行時に一時展開するため、利用者には書き込み可能な一時フォルダーと空き容量が必要。 |
| `licenses-<version>.zip` | 実行せずに閲覧できるアプリの LICENSE と第三者の通知。両形式の共通分と形式固有の差を記載する。 |
| `live-subtitle-generator-<version>-source.zip` | 固定コミットのアプリソース、Web 資材、`native/`、収録ヘッダー、パッケージング手順を含む。 |
| `third-party-sources-<version>-*.zip` と `THIRD-PARTY-SOURCES.md` | Gyan の FFmpeg、PyAV 側の FFmpeg と依存、Pedalboard と静的依存など、ライセンス上必要な部品別の対応ソースと対応表。 |
| `SHA256SUMS.txt` | 配布するすべての添付資材を対象とした SHA-256。 |

GitHub がタグから生成するソース ZIP と tar.gz はアプリ本体の出典にも使える。
第三者ソースの収録内容と公開時点のハッシュを固定するため、添付するソース資材を用意する。
アプリ ZIP は `git archive --format=zip --prefix=live-subtitle-generator-<version>/ --output=<output.zip> <commit>` を起点とし、追跡済みファイルに含まれる設定、過去の画像、個人情報とメタデータも検査する。
GitHub のアセット上限は 1 ファイルあたり 2 GiB 未満で、必要ならソースを部品単位に分ける。 [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) [GitHub のソースアーカイブ](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)

### Python 未導入環境での確認

**実機検証が必要。** サポートする Windows x64 の版ごとに、標準ユーザー、Python・Visual Studio 未導入のクリーンな VM または実機で公開候補の両形式を確認する。
WebView2 Evergreen と適切な Windows CLR、MSVC/UCRT の状態を記録し、前提を満たす場合と不足する場合の起動結果を分ける。
WebView2 は Microsoft 公式の Evergreen インストーラーを案内できる。
Microsoft のシステム DLL への import は観測済みだが、PE 検査から動的な DLL ロードや安全に利用できる最低 OS 版は確定できない。 [WebView2 の配布](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution) [Windows Sandbox](https://learn.microsoft.com/windows/security/application-security/application-isolation/windows-sandbox/)

起動、初回起動時のネットワークとファイル生成、終了後の一時展開の扱い、モデル導入と CPU 認識、WAV/MP3、デバイス、トレイ、ホットキー、OBS、ライセンス画面を確認する。
必要な機器が VM に見えない場合は対象機能を実機で試す。
EXE と ZIP をブラウザーでダウンロードしたときの SmartScreen、Smart App Control、Defender、管理端末のポリシーも記録する。 [検証項目](testing.md) [SmartScreen の挙動](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

**対応不要。** 初回無償配布の構成に有償のコード署名は含めない。
署名なしの候補は発行元を Windows 上で検証できず、ファイルごとに評価が蓄積するため、新しい版で警告またはブロックが起き得る。
Release ノートに署名状態と制約を記載する。
SHA-256 は正規の掲載値との一致確認に使う。 [Microsoft の SmartScreen 説明](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation) [Smart App Control](https://learn.microsoft.com/windows/apps/develop/smart-app-control/overview)

### 公開前チェックリスト

1. [ ] ビルド専用 venv で解決済み依存、wheel の取得元とハッシュ、Python、PyInstaller、MSVC、SDK を確定する。固定していない依存も記録し、Git タグとクリーンなソースを確定する。
2. [ ] [README の配布用コマンド](../README.md#バージョン管理と配布) で両形式を生成する。ZIP 内と EXE 内の一覧、必須ファイル、PE と JSON の版を照合する。OS 側の動的依存と音声機器はクリーン環境で確認する。
3. [ ] 両形式の最終ペイロードとソース資材を検査する。個人パスと認証情報、録音と設定、不要な開発用ファイル、外部公開できる画像の内容とメタデータを確認する。対象版の脆弱性を照会する。
4. [ ] 第三者の通知と対応ソースを照合し、取得したソースから主要なネイティブ部品をビルドできることを確認する。残る再配布許諾と互換性を判断する。
5. [ ] 添付するファイルを確定した後、配布用ディレクトリで SHA-256 を計算する。例として `Get-FileHash -Algorithm SHA256 -LiteralPath <asset>` を使い、小文字のハッシュ、空白2つ、配布ファイル名の順に `SHA256SUMS.txt` へ記録する。
6. [ ] GitHub Release を下書きし、必要環境、署名状態、モデルの取得先、通知、ソースとチェックサムへのリンクを記載する。アップロード済みファイルのダウンロードとハッシュ照合を行い、公開後に認証なしで全アセットに到達できることを確認する。 [GitHub の作成手順](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)

## 実収録の Python パッケージ

ビルド情報と成果物の通知で確認した 43 件を記載する。
表のライセンスは Python パッケージ本体の表記または付属の本文で、リンクは公開版または上流ソースの取得先。
MIT/BSD/PSF 系は著作権と許諾文、Apache-2.0 は加えて該当する NOTICE を保持する。
版が判明している Python パッケージの確認と、wheel に入る全ネイティブコードの出典確定は別々に行う。

| パッケージ | 版 | パッケージ側のライセンス | 判定 |
| --- | --- | --- | --- |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT | 確認済み |
| [appdirs](https://pypi.org/project/appdirs/1.4.4/) | 1.4.4 | MIT | 確認済み |
| [av](https://pypi.org/project/av/19.0.2/) | 19.0.2 | BSD-3-Clause | 対応が必要 |
| [bottle](https://pypi.org/project/bottle/0.13.5/) | 0.13.5 | MIT | 確認済み |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 | 確認済み |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause | 確認済み |
| [clr-loader](https://pypi.org/project/clr-loader/0.3.1/) | 0.3.1 | MIT (同梱本文) | 対応が必要 |
| [colorama](https://pypi.org/project/colorama/0.4.6/) | 0.4.6 | BSD | 確認済み |
| [ctranslate2](https://pypi.org/project/ctranslate2/4.9.1/) | 4.9.1 | MIT | 対応が必要 |
| [faster-whisper](https://pypi.org/project/faster-whisper/1.2.1/) | 1.2.1 | MIT | 対応が必要 |
| [filelock](https://pypi.org/project/filelock/4.3.2/) | 4.3.2 | MIT | 確認済み |
| [fsspec](https://pypi.org/project/fsspec/2026.9.0/) | 2026.9.0 | BSD-3-Clause | 確認済み |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT | 確認済み |
| [httpcore2](https://pypi.org/project/httpcore2/2.16.2/) | 2.16.2 | BSD-3-Clause | 確認済み |
| [httpx2](https://pypi.org/project/httpx2/2.16.2/) | 2.16.2 | BSD-3-Clause | 確認済み |
| [huggingface-hub](https://pypi.org/project/huggingface-hub/2.5.0/) | 2.5.0 | Apache-2.0 | 確認済み |
| [idna](https://pypi.org/project/idna/3.20/) | 3.20 | BSD-3-Clause | 確認済み |
| [numpy](https://pypi.org/project/numpy/2.5.5/) | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 対応が必要 |
| [onnxruntime](https://pypi.org/project/onnxruntime/1.32.0/) | 1.32.0 | MIT | 対応が必要 |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause | 確認済み |
| [pedalboard](https://pypi.org/project/pedalboard/0.9.26/) | 0.9.26 | GPLv3 | 対応が必要 |
| [Pillow](https://pypi.org/project/Pillow/13.0.0/) | 13.0.0 | MIT-CMU | 対応が必要 |
| [proxy-tools](https://pypi.org/project/proxy-tools/0.1.0/) | 0.1.0 | MIT | 確認済み |
| [psutil](https://pypi.org/project/psutil/7.2.2/) | 7.2.2 | BSD-3-Clause | 確認済み |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause | 確認済み |
| [Pygments](https://pypi.org/project/Pygments/2.21.0/) | 2.21.0 | BSD-2-Clause | 確認済み |
| [PyInstaller](https://pypi.org/project/PyInstaller/6.22.3/) | 6.22.3 | GPLv2-or-later + 例外、runtime hooks は Apache-2.0 | 確認済み |
| [pystray](https://pypi.org/project/pystray/0.19.5/) | 0.19.5 | LGPLv3 | 対応が必要 |
| [pytest](https://pypi.org/project/pytest/9.2.0/) | 9.2.0 | MIT | 対応が必要。開発用コードを除外する。 |
| [pythonnet](https://pypi.org/project/pythonnet/3.2.1/) | 3.2.1 | MIT | 確認済み |
| [pywebview](https://pypi.org/project/pywebview/6.2.1/) | 6.2.1 | BSD-3-Clause | 対応が必要 |
| [pywin32](https://pypi.org/project/pywin32/312/) | 312 | PSF 表記、個別通知あり | 対応が必要。収録を固定する。 |
| [PyYAML](https://pypi.org/project/PyYAML/6.0.4/) | 6.0.4 | MIT | 確認済み |
| [SciPy](https://pypi.org/project/scipy/1.18.1/) | 1.18.1 | BSD-3-Clause、同梱 DLL は複合条件 | 対応が必要 |
| [setuptools](https://pypi.org/project/setuptools/84.2.1/) | 84.2.1 | MIT | 対応が必要。ベンダー依存の通知を確認する。 |
| [six](https://pypi.org/project/six/1.17.0/) | 1.17.0 | MIT | 確認済み |
| [sounddevice](https://pypi.org/project/sounddevice/0.5.6/) | 0.5.6 | MIT | 対応が必要 |
| [tokenizers](https://pypi.org/project/tokenizers/0.23.3/) | 0.23.3 | Apache-2.0 | 対応が必要 |
| [tqdm](https://pypi.org/project/tqdm/4.70.1/) | 4.70.1 | MPL-2.0 AND MIT | 対応が必要。適用ファイル、対応ソースと通知を確認する。 |
| [truststore](https://pypi.org/project/truststore/0.10.5/) | 0.10.5 | MIT | 確認済み |
| [typing-extensions](https://pypi.org/project/typing-extensions/4.16.0/) | 4.16.0 | PSF-2.0 | 確認済み |
| [webrtcvad-wheels](https://pypi.org/project/webrtcvad-wheels/2.0.14.post1/) | 2.0.14.post1 | MIT、WebRTC 由来の個別通知あり | 対応が必要 |
| [wheel](https://pypi.org/project/wheel/0.46.3/) | 0.46.3 | MIT | 対応が必要。実行時の必要性を確認する。 |

### Python 配布一覧に現れない依存

次の版はローカルの依存メタデータで確認した。
当該成果物では配布パッケージとして収録一覧に現れないため、独立した実行時パッケージとしての通知収集は対応不要。
公開候補のビルド構成が変わった場合や、runtime hook とベンダー化された一部分を取り込む場合は、実体と許諾を再確認する。
とくに Analysis 用 hook と成果物に添付される runtime hook は扱いが異なる。 [PyInstaller の hook 文書](https://pyinstaller.org/en/stable/hooks.html)

| 分類 | パッケージと版、上流の許諾 |
| --- | --- |
| ビルド | [altgraph 0.17.5](https://pypi.org/project/altgraph/0.17.5/) MIT、[pefile 2024.8.26](https://pypi.org/project/pefile/2024.8.26/) MIT、[pywin32-ctypes 0.2.3](https://pypi.org/project/pywin32-ctypes/0.2.3/) BSD-3-Clause、[pyinstaller-hooks-contrib 2026.10](https://pypi.org/project/pyinstaller-hooks-contrib/2026.10/) GPL 系と Apache-2.0（hook ごとのヘッダーを参照）。 |
| 開発 | [Ruff 0.15.4](https://pypi.org/project/ruff/0.15.4/) MIT、[Playwright 1.65.2](https://pypi.org/project/playwright/1.65.2/) Apache-2.0、[greenlet 3.5.6](https://pypi.org/project/greenlet/3.5.6/) MIT AND PSF-2.0、[iniconfig 2.3.1](https://pypi.org/project/iniconfig/2.3.1/) MIT、[pluggy 1.7.0](https://pypi.org/project/pluggy/1.7.0/) MIT。 |
| ASR の間接依存 | [hf-xet 1.8.0](https://pypi.org/project/hf-xet/1.8.0/) Apache-2.0、[flatbuffers 25.12.19](https://pypi.org/project/flatbuffers/25.12.19/) Apache-2.0、[protobuf 7.36.2](https://pypi.org/project/protobuf/7.36.2/) BSD-3-Clause。これは Python パッケージの一覧であり、ONNX Runtime に内包される C/C++ コードの確認は残る。 |
| ノイズ抑制と描画 | [noisereduce 3.0.3](https://pypi.org/project/noisereduce/3.0.3/) MIT、[matplotlib 3.10.8](https://pypi.org/project/matplotlib/3.10.8/) Matplotlib License、[contourpy 1.4.0](https://pypi.org/project/contourpy/1.4.0/) BSD-3-Clause、[cycler 0.12.1](https://pypi.org/project/cycler/0.12.1/) BSD 系、[fonttools 4.69.1](https://pypi.org/project/fonttools/4.69.1/) MIT、[joblib 1.5.3](https://pypi.org/project/joblib/1.5.3/) BSD-3-Clause、[kiwisolver 1.5.1](https://pypi.org/project/kiwisolver/1.5.1/) BSD 系、[pyparsing 3.3.3](https://pypi.org/project/pyparsing/3.3.3/) MIT、[python-dateutil 2.9.0.post0](https://pypi.org/project/python-dateutil/2.9.0.post0/) Apache-2.0 または BSD-3-Clause。 |

Python 3.13 以前の分岐は [pythonnet 3.0.5](https://pypi.org/project/pythonnet/3.0.5/) と [clr-loader 0.2.10](https://pypi.org/project/clr-loader/0.2.10/) を指定する。
両方とも MIT として公開されている。
ここで検査した CPython 3.14.4 成果物には該当しない。

## 一般公開までの優先順位

1. **公開可否の確定。** Gyan FFmpeg の下位依存とビルドレシピを揃える。Pedalboard は上流と同じ MSVC で再検証する。PyAV は FFmpeg DLL のソースからの再ビルドと、LGPL 適用部品の再結合条件を確認する。cuDNN、Intel OpenMP、ASIO SDK、MSVC/UCRT の同梱条件を確定する。現構成で権利やソースを確保できない部品は、公開向けのビルド構成を見直す。
2. **収録と通知の修正。** 通知キャッシュと特定の開発用モジュールを除外したビルドに対して、残る開発用および異なるアーキテクチャのファイルの必要性を確認する。ネイティブ部品の実体、許諾、ソースの照合表とハッシュを作り、依存の固定とアーカイブ内のパス・認証情報検査を再現可能にする。
3. **公開候補の検証。** タグ付きのクリーンな環境で再ビルドし、Python 未導入の Windows と音声機器で両形式を試す。通知のオフライン閲覧、脆弱性照会、署名なしの場合の警告を確認する。
4. **公開作業。** 検証した候補、対応ソース、通知、チェックサムを同じ Release に添付し、配布元からダウンロードしたファイルと記録を照合する。
