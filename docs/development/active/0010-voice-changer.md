# 出力専用ボイスチェンジャー

状態は実装中。対象は Windows x64 のバイパス出力。

文字起こしは補正済みフレームと入力時刻を使用する。録音 Sink と診断セッションの raw / processed も同じ位置から取得する。変声を共通 Pipeline に登録すると保存音声と認識条件まで変わるため、デバイス出力に独立した状態を持たせる。

Signalsmith Stretch 1.3.2 は等長の入出力、ピッチ補償付きフォルマント倍率、入出力レイテンシー取得に対応する。公式 Python ラッパーの公開 wheel は現行の CPython 3.14 用がなく、Pedalboard の PitchShift は独立したフォルマント設定を公開していない。Rubber Band R3 は独立調整に対応するが、出力サンプル数の変動を吸収する FIFO が必要になる。libsonare の Python 配布対象は Linux と macOS。Stretch の C ABI を ctypes から利用する。

制御スレッドがストリームごとのエンジンを準備し、コールバックが設定と状態をブロック単位で使用する。Dry 側をアルゴリズム遅延だけ遅らせて Wet と合成し、最終段でピークを制限する。切替には短いフェードを設ける。失敗時は元の出力を継続する。

設定と音声プリセットに同じ検証範囲を適用する。起動時に限り保存した有効状態を解除する。DLL は両配布形式に収録し、MIT の著作権表示・許諾文を同梱する。GPL 配布時の対応ソースにはラッパー、使用ヘッダー、ビルド手順を含める。

- [Stretch の API とライセンス](https://github.com/Signalsmith-Audio/signalsmith-stretch/tree/88061fd4eda56a2353c5d65c74aa3f4ccf76f9da)
- [Linear 0.6.6](https://github.com/Signalsmith-Audio/linear/tree/7bb1c8f36794d6980080ce817c91f8da8fe56a66)
- [Python ラッパーの配布一覧](https://pypi.org/project/python-stretch/0.3.1/#files)
- [Rubber Band R3 API](https://github.com/breakfastquay/rubberband/blob/default/rubberband/RubberBandStretcher.h)
- [libsonare の対応環境](https://pypi.org/project/libsonare/)
