# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Streaming polyphase resampling for 16 kHz recognition."""

from fractions import Fraction
from math import ceil

import numpy as np
from scipy.signal import resample_poly


class StreamingResampler:
    """Keep the polyphase filter's real context at internal boundaries."""

    def __init__(self, samplerate):
        ratio = Fraction(16000, samplerate)
        self.up, self.down = ratio.numerator, ratio.denominator
        self.step = samplerate
        # upfirdn aligns output to multiples of down on the upsampled grid.
        # Round source context to down so the same phase is used on each window.
        half_width = 10 * max(self.up, self.down)
        self.context = (
            0
            if self.up == self.down
            else ceil(half_width / (self.up * self.down)) * self.down
        )
        self.left = np.empty(0, dtype=np.float32)
        self.pending = np.empty(0, dtype=np.float32)

    def _convert(self, length, right):
        samples = np.concatenate((self.left, self.pending[: length + right]))
        output = resample_poly(samples, self.up, self.down)
        start = len(self.left) * self.up // self.down
        count = (length * self.up + self.down - 1) // self.down
        if self.context:
            self.left = samples[
                len(self.left) + length - self.context : len(self.left) + length
            ].copy()
        self.pending = self.pending[length:]
        return output[start : start + count]

    def feed(self, mono):
        if not self.context:
            yield mono
            return
        self.pending = np.concatenate((self.pending, mono))
        while len(self.pending) >= self.step + self.context:
            yield self._convert(self.step, self.context)

    def flush(self):
        return (
            self._convert(len(self.pending), 0) if len(self.pending) else self.pending
        )
