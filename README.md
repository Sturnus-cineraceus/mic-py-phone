# pymic

pymic はマイクのリアルタイム加工と録音、マイクや WAV のローカル文字起こしができるデスクトップアプリです。
UI は `pywebview` で表示します。
`python -m pymic` または `python main.py` で起動できます。

---

## クイックスタート

1. 仮想環境の作成と有効化（PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. 依存関係のインストール

```powershell
pip install -r requirements.txt
```

3. 起動

```powershell
python -m pymic
# 互換性のため: python main.py
```

---

## ファイル構成（主なもの）

- [main.py](main.py) — 互換用の薄いラッパー
- [pymic/](pymic) — アプリ本体（`app.py`, `api.py`, `__main__.py` など）
- [web/index.html](web/index.html) — UI 資産

必要に応じて `pywebview` の GUI バックエンド（例: `pywebview[qt]`）を指定してください。

---

## PyInstaller でのビルド（Windows 例）

1. PyInstaller をインストール

```powershell
pip install pyinstaller
```

2. 単一ファイル（配布向け）

```powershell
pyinstaller --onefile --noconsole --add-data "web;web" --additional-hooks-dir build_tools/pyinstaller_hooks main.py
```

3. ワンフォルダ（開発向け）

```powershell
pyinstaller --onedir --noconsole --add-data "web;web" --additional-hooks-dir build_tools/pyinstaller_hooks main.py
```

注意点:
- `--add-data "web;web"` は実行時に `web` フォルダを含めます。Linux/macOS の場合は `:` を区切りに使用します（例: `--add-data "web:web"`）。
- デバッグ時は `--noconsole` を外すとコンソール出力が見えて便利です。
- 出力は `dist\\main.exe`（`--onefile`）または `dist\\main\\`（`--onedir`）になります。

実行例:

```powershell
.\\dist\\main.exe
# または
.\\dist\\main\\main.exe
```

---

## 開発ルール

- **コミット前にフォーマットを実行**: コードをコミットする前に、必ず次のコマンドでフォーマットを行ってください。

```powershell
ruff format .
```

このリポジトリでは `ruff` をフォーマッタとして利用します。未インストールの場合は `pip install ruff` で導入してください。

---

## 追加情報

必要に応じて、`pywebview` のバックエンドや PyInstaller のオプションを調整してください。問題があれば Issue を作成してください。

---

## 音質調整の目安（ノイズ対策）

- ノイズゲート閾値: `-90`〜`0` dB の範囲で調整可能（初期値 `-40` dB）
- ノイズリダクション強さ: `0.0`〜`1.0`（初期値 `0.9`）
- コンプレッサー: ON/OFF、閾値、比率、アタック/リリース、メイクアップに対応

現在のUIは初心者向けに、各機能を **ON/OFF + 強さ（弱/中/強）** で操作できます。

- ノイズカット(ゲート)
- 低音ノイズカット(HPF)
- ノイズリダクション
- 声の聞き取り補正(コンプレッサー)

`pedalboard` が利用可能な環境では、ゲート/HPF/コンプレッサーに `pedalboard` エンジンを優先使用します。

```powershell
python -m pip install pedalboard
```

ホワイトノイズが残る場合は、まず次の順で調整すると安定しやすいです。

1. HPF を有効化（80〜120 Hz）
2. ノイズリダクション強さを `0.85`〜`1.0` で調整
3. ゲート閾値を `-50`〜`-35` dB 目安で調整
4. コンプレッサーのメイクアップを上げすぎない（ノイズ再増幅を防ぐ）

---

## 開発時の ffmpeg 取り扱い（同梱の手順）

このプロジェクトではリポジトリに ffmpeg バイナリを含めません。開発中や配布ビルドで mp3 出力を有効にするため、ビルド時に ffmpeg をダウンロードして同梱する仕組みを用意しています。

推奨ワークフロー:

- 自動化（推奨）: リポジトリルートで `python build_dist.py` を実行すると、`build/ffmpeg` に ffmpeg をダウンロードして展開し、PyInstaller を呼び出して ffmpeg をビルド成果物に同梱します。

	実行例:

	```powershell
	python build_dist.py
	```

- 手動（開発用）: 既に ffmpeg を入手している場合は、プロジェクト内の `build/ffmpeg/bin/` に `ffmpeg.exe` を配置してください（Windows）。スクリプトは `build/ffmpeg/bin` にある ffmpeg を検出します。

	- ダウンロード先の一例（Windows）: https://www.gyan.dev/ffmpeg/builds/
	- ZIP を展開し、中の `ffmpeg.exe` を `build/ffmpeg/bin/` にコピーします。

代替: システム全体の PATH に `ffmpeg` が含まれていれば、何も配置する必要はありません。

注意点:

- ビルドスクリプトはインターネット接続を必要とします（自動ダウンロード時）。
- `ffmpeg` の配布ライセンスを確認の上で利用してください。
- リポジトリにバイナリを含めないため、`build/ffmpeg` を `.gitignore` に追加することを推奨します（まだ `.gitignore` を使っていない場合は、任意で追加してください）。

問題があれば手順を調整しますので教えてください。

## 文字起こし

ソースから実行する場合は、文字起こしを使う仮想環境に認識エンジンを追加します。

```powershell
python -m pip install faster-whisper==1.2.1
python -m pymic
```

1. 「文字起こし」を開き、「モデル管理」から Whisper small をダウンロードします。軽量な base や導入済みの CTranslate2 モデルフォルダーも選択できます。
2. 入力にマイクまたは PCM WAV を選びます。WAV の処理にはマイクやスピーカーが不要です。マイクは「音声」画面で選択します。
3. 言語と演算デバイスを選び、文字起こしを ON にします。起動時は OFF で、初期言語は日本語です。NVIDIA GPU を選ぶには対応する CUDA と cuDNN が必要です。 [faster-whisper の GPU 要件](https://github.com/SYSTRAN/faster-whisper#gpu)
4. 結果のコピー、または UTF-8 の TXT、SRT、JSON 保存ができます。OFF にすると受け付け済みの音声まで処理します。「認識を中止」は未確定の仕事を打ち切ります。

モデルの標準保存先は実行ファイルと同じ階層の `models/` です。
ソース実行時はリポジトリ直下となります。
取得途中のファイルも選択した保存先の配下に置きます。
モデルは明示操作で取得でき、取得後の音声認識はローカルで動作します。
文字起こし入りの実行ファイルを作る場合は、ビルド環境に上記エンジンをインストールします。
ダウンロード済みのモデルは配布物と別に管理します。

バイパスが動作中なら、その処理後音声を文字起こしに使います。
マイク専用入力からバイパスに移行するときは、文字起こしを停止してバイパスを開始し、文字起こしを再開します。
新しい認識を開始すると前回の結果はクリアされます。
画面には最新 200 件を時刻順に表示し、コピーと保存は直近 10,000 件分を対象にします。

モデルの比較と検証結果は [文字起こしの詳細設計](docs/transcription-design.md#9-実装と検証結果) を参照してください。

## 音声プリセット

「音声」の「音声プリセット」から、現在の加工設定を名前付きで保存できます。
既存のプリセットは適用、更新、名前の変更、複製、削除ができます。
別の PC への移行には JSON の書き出しと読み込みを使います。

プリセットにはマイクやスピーカーのデバイス番号、文字起こしのモデル設定は含まれません。
既存の単一設定は「以前の設定」として表示されます。
プリセットの保存先は従来の `settings.json` と同じフォルダーの `presets.json` です。
直前の版を `presets.backup.json` に保持し、読み込みに失敗した際に復元を試みます。
