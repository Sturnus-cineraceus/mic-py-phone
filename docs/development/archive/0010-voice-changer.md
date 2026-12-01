# 出力専用ボイスチェンジャー

状態は完了。対象は Windows x64 のバイパス出力。

文字起こしは補正済みフレームと入力時刻を使用する。録音 Sink と診断セッションの raw / processed も同じ位置から取得する。変声を共通 Pipeline に登録すると保存音声と認識条件まで変わるため、デバイス出力に独立した状態を持たせる。

Signalsmith Stretch 1.3.2 は等長の入出力、ピッチ補償付きフォルマント倍率、入出力レイテンシー取得に対応する。上流 README で紹介されている Python ラッパーの公開 wheel は現行の CPython 3.14 用がなく、Pedalboard の PitchShift は独立したフォルマント設定を公開していない。Rubber Band R3 は独立調整に対応するが、出力サンプル数の変動を吸収する FIFO が必要になる。libsonare の Python 配布対象は Linux と macOS。Stretch の C ABI を ctypes から利用する。

制御スレッドがストリームごとのエンジンを準備し、コールバックが設定と状態をブロック単位で使用する。Dry 側をアルゴリズム遅延だけ遅らせて Wet と合成し、最終段でピークを制限する。切替には短いフェードを設ける。失敗時は元の出力を継続する。

設定と音声プリセットに同じ検証範囲を適用する。起動時に限り保存した有効状態を解除する。DLL は両配布形式に収録し、MIT の著作権表示・許諾文を同梱する。GPL 配布時の対応ソースにはラッパー、使用ヘッダー、ビルド手順を含める。

- [Stretch の API とライセンス](https://github.com/Signalsmith-Audio/signalsmith-stretch/tree/88061fd4eda56a2353c5d65c74aa3f4ccf76f9da)
- [Linear 0.6.6](https://github.com/Signalsmith-Audio/linear/tree/7bb1c8f36794d6980080ce817c91f8da8fe56a66)
- [Python ラッパーの配布一覧](https://pypi.org/project/python-stretch/0.3.1/#files)
- [Rubber Band R3 API](https://github.com/breakfastquay/rubberband/blob/default/rubberband/RubberBandStretcher.h)
- [libsonare の対応環境](https://pypi.org/project/libsonare/)

## 採用条件の検証

CPython 3.14 x64 で合成信号を入力し、ピッチ、共鳴帯域、遅延補正、ブロック分割を検証した。
分析窓は 50 ms、処理間隔は 10 ms とし、計算を分散した。
48 kHz では変声エンジンが返す遅延は 2,880 サンプルで、Dry と Wet の等倍出力でもこのずれを確認した。

下表はピッチ +5 半音、フォルマント +20%、Wet 75% で、60 秒分の合成信号を待ち時間なしで処理した結果である。
CPU はプロセス CPU 時間を音声の長さで割った 1 コア換算の値である。

| 入力 | ブロック長 | 処理中央値 | 99% 点 | 最大 | CPU | ブロック期限超過 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 48 kHz、モノラル | 480 | 0.202 ms | 0.382 ms | 0.914 ms | 2.03% | 0 / 6000 |
| 48 kHz、ステレオ | 480 | 0.305 ms | 0.568 ms | 1.131 ms | 3.23% | 0 / 6000 |
| 44.1 kHz、ステレオ | 128 | 0.129 ms | 0.283 ms | 3.013 ms | 4.64% | 1 / 20672 |

物理デバイスの往復遅延、OBS での音声同期、発話を聞いた際の自然さは別途評価する。
