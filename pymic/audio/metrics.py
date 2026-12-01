# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Signal statistics shared by recognition and session diagnostics."""

import numpy as np


def audio_stats(samples):
    data = np.asarray(samples, dtype=np.float64)
    rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
    return dict(
        rms=rms,
        peak=float(np.max(np.abs(data))) if data.size else 0.0,
        dbfs=20 * float(np.log10(rms)) if rms else None,
        clipping=int(np.count_nonzero(np.abs(data) >= 1)),
    )
