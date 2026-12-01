# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""WebRTC voice activity detection and utterance segmentation."""

from collections import deque

import numpy as np

from ..audio.metrics import audio_stats


class UtteranceDetector:
    """WebRTC VAD at 16 kHz with 300 ms pre-roll, 510 ms silence and 15 s limit."""

    def __init__(self, is_speech=None):
        if is_speech is None:
            import webrtcvad

            vad = webrtcvad.Vad(2)

            def is_speech(frame):
                return vad.is_speech(
                    (np.clip(frame, -1, 1) * 32767).astype("<i2").tobytes(), 16000
                )

        self.is_speech = is_speech
        self.pending = np.empty(0, dtype=np.float32)
        self.pre = deque(maxlen=10)
        self.active = []
        self.silence = 0
        self.position = 0
        self.start = 0
        self.on_frame = None
        self.completed = deque()
        self.speech_frames = self.nonspeech_frames = self.preroll = 0

    def feed(self, samples):
        self.pending = np.concatenate(
            (self.pending, np.asarray(samples, dtype=np.float32))
        )
        output = []
        while len(self.pending) >= 480:
            frame, self.pending = self.pending[:480], self.pending[480:]
            speech = self.is_speech(frame)
            if self.on_frame:
                self.on_frame(self.position, bool(speech))
            if self.active:
                self.speech_frames += int(speech)
                self.nonspeech_frames += int(not speech)
                self.active.append(frame)
                self.silence = 0 if speech else self.silence + 1
                if self.silence >= 17 or len(self.active) >= 500:
                    output.append(
                        self._finish("silence" if self.silence >= 17 else "max_length")
                    )
            elif speech:
                self.start = self.position - len(self.pre) * 480
                self.preroll = len(self.pre)
                self.speech_frames, self.nonspeech_frames = 1, len(self.pre)
                self.active = list(self.pre) + [frame]
                self.pre.clear()
                self.silence = 0
            else:
                self.pre.append(frame)
            self.position += 480
        return output

    def _finish(self, reason="flush"):
        data = np.concatenate(self.active)
        result = (self.start / 16000, data)
        self.completed.append(
            dict(
                start_sample=self.start,
                end_sample=self.start + len(data),
                samples=len(data),
                duration=len(data) / 16000,
                speech_frames=self.speech_frames,
                nonspeech_frames=self.nonspeech_frames,
                speech_seconds=self.speech_frames * 0.03,
                preroll_samples=self.preroll * 480,
                trailing_silence_samples=self.silence * 480,
                end_reason=reason,
                **audio_stats(data),
            )
        )
        self.active = []
        self.silence = 0
        return result

    def flush(self, reason="flush"):
        if len(self.pending) and not self.active:
            padded = np.pad(self.pending, (0, 480 - len(self.pending)))
            if self.is_speech(padded):
                self.start = self.position - len(self.pre) * 480
                self.preroll = len(self.pre)
                self.speech_frames, self.nonspeech_frames = 1, len(self.pre)
                self.active = list(self.pre)
                self.active.append(self.pending)
                self.pending = np.empty(0, dtype=np.float32)
        if not self.active:
            return []
        if len(self.pending):
            self.active.append(self.pending)
            self.pending = np.empty(0, dtype=np.float32)
        return [self._finish(reason)]
