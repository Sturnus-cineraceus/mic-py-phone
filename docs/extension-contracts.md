# 音声処理コンポーネントの拡張契約

処理経路はマイクと WAV で制御スレッドが異なる。
音声コールバックで実行してよい処理と、別のワーカーに渡す処理を次の契約で分ける。

新しい拡張コードは表に示す実装モジュールから import する。
既存の拡張コード向けに `pymic.audio_sources`、`pymic.pipeline`、`pymic.processors`、`pymic.sink_manager`、`pymic.transcription`、`pymic.transcription_session`、`pymic.model_manager` からの拡張クラスの import も利用できる。

| コンポーネント | 責務とライフサイクル | 所有権とエラー |
| --- | --- | --- |
| [AudioSource](../pymic/audio/sources.py) | `start(on_frame, on_finished, realtime=...)` で供給を開始する。`request_stop()` は停止を要求し、`stop()` はソースワーカーを待つ。 | `AudioFrame` はフレーム×チャネルの float32 とサンプルレート、ソース開始からのサンプル位置を持つ。専用マイクは PortAudio のバッファーをコピーする。停止、EOF、例外を `on_finished` で一度通知する。 |
| [Processor](../pymic/dsp/processors.py) | コンストラクターはサンプルレート、チャネル数、処理固有の設定を受ける。`set_params` はブロック間で設定を更新する。`process` は配列の形状とサンプル数を保つ。 | Pipeline が一つの処理スレッドから呼び出す。入力を借用し、破壊的な変更を避ける。状態をブロック間で保持し、ファイル I/O や待機は処理スレッドの外で行う。 |
| [Pipeline](../pymic/audio/pipeline.py) | 1 ストリームにつき 1 インスタンスを制御側が作成し、`start` と `stop` を呼ぶ。DSP の順序は `stages` が決める。 | 制御側は `apply_settings` に完全な設定を渡す。Pipeline は設定をコピーし、処理側でブロック境界に更新する。例外は呼び出し元へ伝える。バイパスは該当ブロックの出力を消音し、ファイル文字起こしはセッションにエラーを返す。 |
| [Sink](../pymic/audio/sinks.py) | `consume(frames, meta)` を持つオブジェクト、またはフレームを受ける関数を `register` する。停止時は `unregister` で受け付け済みのフレームを処理する。 | Sink ごとに有界キューを持ち、ワーカーに独立したコピーを渡す。`consume` はその Sink の 1 スレッドで順次呼び出す。キュー超過と例外は集計する。Sink は有限時間で戻り、同じワーカーから自身を解除しない。 |
| [TranscriptionEngine](../pymic/transcription/engine.py) | 認識セッションのファクトリーが選択済みのローカルモデルとデバイスから生成する。ワーカーの `transcribe(samples, language)` は 16 kHz の float32 モノラルを受け、発話内の相対秒とテキストを返す。 | ワーカーが処理を直列化し、利用終了後に `close` を呼ぶ。エンジンは渡されたバッファーを変更しない。例外はセッションのエラーに反映する。 |
| [ModelManager](../pymic/transcription/model_manager.py) | モデル一覧、ローカル検証、取得、キャンセル、削除を担当する。`close` は取得をキャンセルしてワーカーを待つ。 | 取得と進捗の更新をロックで保護する。検証済みファイルの一時配置から確定配置までは同じ保存先で行う。利用中モデルの削除や保存先の変更は TranscriptionControls が調停する。 |

## デバイス出力専用の変声処理

制御側はストリーム開始時と有効化時にエンジンを生成する。
コールバックは各ブロックの先頭でエンジンと設定の組を一度取得する。
エンジンはフレーム数とチャネル数を保ち、入力を上書きせず、原音との合成に必要な遅延をサンプル数で返す。
変声の例外時は原音を出力し、エラーと有効状態を UI に反映する。
新しいエンジンもこの出力分岐に接続する。

## DSP 段の追加

次の Processor は設定の `factor` をブロックに適用する。
設定を変更した場合と異なる位置でブロックを分割した場合を、合成信号で検証できる。

```python
from pymic.audio.pipeline import BypassPipeline
from pymic.dsp.processors import Processor


class Scale(Processor):
    def process(self, frames):
        return frames * self.params["factor"]


class CustomPipeline(BypassPipeline):
    stages = BypassPipeline.stages + (
        ("_scale", "scale", Scale, {"factor": ("factor", 1.0)}),
    )


pipeline = CustomPipeline(48000, 1, {"scale": {"enabled": True, "factor": 0.5}})
```

アプリの組み込み段として追加するときは、`BypassPipeline.stages` に段を定義する。
設定を GUI やプリセットで操作する場合は、API の設定スナップショット、値の検証、プリセットのスキーマにも同じ項目を定義する。

## 入力と出力の追加

新しいファイル入力は `AudioSource.frames()` で `AudioFrame` を順次返す。
`AudioFileSource` を参考にファイルハンドルの解放をイテレーターの終了に結びつけ、`TranscriptionControls.start` の入力選択で組み込む。

メーターやファイル出力を追加する場合は、`consume` を実装して `SinkManager.register(sink, maxsize=32)` に渡す。
終了時は返された ID を使って `unregister` し、結果の欠落数とエラー数を確認してから、Sink が所有するファイルや接続を閉じる。

## 認識エンジンの追加

`TranscriptionEngine` を実装し、`TranscriptionSession(engine_factory=...)` に `(path, device)` を受け取るファクトリーを渡す。
戻り値の各要素を `(start, end, text)` または `(start, end, text, language)` にそろえる。
テストでは `MockTranscriptionEngine` と同様に、モデルなしで生成できるエンジンを注入する。
管理対象モデルを追加する場合は、モデルの配布元、リビジョン、必要ファイルのサイズとハッシュをカタログに登録する。


## 診断経路の契約

`AudioFrame`には任意の`raw`、`status`、`processing_ms`、`dsp_settings`、`adc_time`を追加した。
既存の3引数での生成は維持する。
バイパスの`raw`は音声コールバック中だけ有効な借用バッファーである。
保持する受け手はコールバックから戻る前にコピーする。
DSP設定も変更せずに参照し、必要な履歴だけを保存キューへ送る。

`TranscriptionWorker`と`TranscriptionSession`は任意の診断保存先を受け取る。
診断用のファイルI/Oは`DiagnosticSession`の専用ワーカーだけが行う。
`emit`と`audio`の失敗は記録の欠落として扱い、認識結果の棄却には使わない。

エンジンのタプル形式の戻り値は維持する。
FasterWhisperEngineは任意の`last_info`と`last_segments`に、その呼び出しで取得した言語情報と信頼度を保持する。
その情報を提供しない独自エンジンでは、診断フィールドを`null`とする。
`TranscriptSegment`には任意の`utterance_id`と`diagnostics`を追加した。
JSONの利用者は追加フィールドを許容し、区間IDを診断ジャーナルとの参照に使う。

セッション形式と再実行時の制約は [文字起こし診断と品質評価](transcription-diagnostics.md) を参照。
