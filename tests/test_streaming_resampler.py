# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import numpy as np
import pytest
from scipy.signal import resample_poly

from pymic.transcription.resampler import StreamingResampler


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 44100, 48000])
def test_streaming_matches_whole_wav_at_arbitrary_block_boundaries(rate):
    samples = np.random.default_rng(1).standard_normal(rate * 3 + 13).astype(np.float32)
    resampler = StreamingResampler(rate)
    actual = []
    for start in range(0, len(samples), 917):
        actual.extend(resampler.feed(samples[start : start + 917]))
    actual.append(resampler.flush())
    expected = resample_poly(samples, 16000, rate)
    np.testing.assert_allclose(np.concatenate(actual), expected, atol=1e-6, rtol=2e-6)
