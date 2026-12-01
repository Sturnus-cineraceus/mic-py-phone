# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Speech recognition engines and Silero checks for conflicting results."""

from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np

_SILERO_FRAME_SAMPLES = 512
_SILERO_SPEECH_THRESHOLD = 0.5


def _silero_probabilities(samples):
    from faster_whisper.vad import get_vad_model

    padding = (-len(samples)) % _SILERO_FRAME_SAMPLES
    return get_vad_model()(np.pad(samples, (0, padding))).reshape(-1)


class TranscriptionEngine(ABC):
    @abstractmethod
    def transcribe(self, samples, language):
        """Return iterable of (start, end, text) relative to the utterance."""

    def close(self):
        """Release engine resources."""


class FasterWhisperEngine(TranscriptionEngine):
    def __init__(self, model_path, device="cpu"):
        # Import and model loading are deliberately delayed until explicitly enabled.
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("faster-whisper をインストールしてください") from exc

        model_path = Path(model_path).resolve()
        if not (model_path / "tokenizer.json").is_file():
            raise ValueError("tokenizer.json がありません")

        self.device = device
        self.last_info = None
        self.last_segments = []
        try:
            self.model = WhisperModel(
                str(model_path),
                device=device,
                compute_type="int8" if device == "cpu" else "float16",
                cpu_threads=4,
                local_files_only=True,
            )
        except RuntimeError as exc:
            self._raise_device_error(exc)

    def transcribe(self, samples, language):
        try:
            self.last_segments = []
            segments, info = self.model.transcribe(
                samples,
                language=language,
                beam_size=5,
                condition_on_previous_text=False,
            )
            self.last_info = dict(
                language=info.language,
                language_probability=getattr(info, "language_probability", None),
            )
            options = info.transcription_options
            speech_probs = None
            verification_error = None
            for segment in segments:
                details = dict(
                    start=segment.start,
                    end=segment.end,
                    text=segment.text,
                    no_speech_prob=segment.no_speech_prob,
                    avg_logprob=segment.avg_logprob,
                    compression_ratio=segment.compression_ratio,
                    temperature=segment.temperature,
                )
                self.last_segments.append(details)
                text = segment.text.strip()
                if not text:
                    continue
                if (
                    options.no_speech_threshold is not None
                    and options.log_prob_threshold is not None
                    and segment.no_speech_prob > options.no_speech_threshold
                    and segment.avg_logprob > options.log_prob_threshold
                ):
                    if speech_probs is None and verification_error is None:
                        try:
                            speech_probs = _silero_probabilities(samples)
                        except Exception as exc:
                            # Keep the decoder result if the optional verification fails.
                            verification_error = str(exc) or type(exc).__name__
                    check = self._verify_speech(
                        segment, samples, speech_probs, verification_error
                    )
                    details["speech_verification"] = check
                    if check["decision"] == "rejected":
                        continue
                yield segment.start, segment.end, text, info.language
        except RuntimeError as exc:
            self._raise_device_error(exc)

    @staticmethod
    def _verify_speech(segment, samples, probabilities, error):
        if error is not None:
            return {"decision": "kept", "reason": "silero_error", "error": error}

        start = max(0, round(segment.start * 16000))
        end = min(len(samples), round(segment.end * 16000))
        centers = (
            np.arange(len(probabilities)) * _SILERO_FRAME_SAMPLES
            + _SILERO_FRAME_SAMPLES // 2
        )
        scoped = probabilities[(centers >= start) & (centers < end)]
        if not scoped.size:
            return {"decision": "kept", "reason": "no_scored_frames"}
        peak = float(scoped.max())
        speech = peak >= _SILERO_SPEECH_THRESHOLD
        return {
            "decision": "kept" if speech else "rejected",
            "reason": "silero_detected_speech" if speech else "silero_no_speech",
            "max_probability": peak,
            "threshold": _SILERO_SPEECH_THRESHOLD,
            "scored_frames": len(scoped),
        }

    def _raise_device_error(self, exc):
        if self.device == "cuda":
            message = str(exc).lower()
            if any(
                term in message
                for term in (
                    "out of memory",
                    "cudaerrormemoryallocation",
                    "failed to allocate",
                )
            ):
                raise RuntimeError(
                    "GPU メモリが不足しています。CPU または軽いモデルを選んでください"
                ) from exc
            if any(
                term in message
                for term in ("cublas", "cudnn", "cuda driver", "cuda failed")
            ):
                raise RuntimeError(
                    f"CUDA の実行に失敗しました。CUDA・cuDNN を確認するか CPU を選んでください ({exc})"
                ) from exc
        raise exc

    def close(self):
        self.model = None


class MockTranscriptionEngine(TranscriptionEngine):
    def __init__(self, text="テスト"):
        self.text = text
        self.closed = False

    def transcribe(self, samples, language):
        return [(0.0, len(samples) / 16000, self.text)]

    def close(self):
        self.closed = True
