# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Speech recognition and the original extension imports."""

from .engine import FasterWhisperEngine, MockTranscriptionEngine, TranscriptionEngine
from .resampler import StreamingResampler
from .vad import UtteranceDetector
from .worker import TranscriptionWorker, TranscriptSegment

__all__ = [
    "FasterWhisperEngine",
    "MockTranscriptionEngine",
    "TranscriptionEngine",
    "StreamingResampler",
    "UtteranceDetector",
    "TranscriptSegment",
    "TranscriptionWorker",
]
