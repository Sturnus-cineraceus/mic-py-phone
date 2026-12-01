# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compatibility imports for audio.sources."""

from .audio.sources import (
    AudioFileSource,
    AudioFrame,
    AudioSource,
    MicrophoneSource,
    TestSignalSource,
)

__all__ = [
    "AudioFileSource",
    "AudioFrame",
    "AudioSource",
    "MicrophoneSource",
    "TestSignalSource",
]
