// Copyright (c) 2026 frontier lord
// SPDX-License-Identifier: GPL-3.0-or-later
#include <memory>
#include "vendor/signalsmith-stretch.h"

namespace {
struct Voice {
    static constexpr int capacity = 512;
    signalsmith::stretch::SignalsmithStretch<float> stretch{1};
    int channels;
    std::vector<float> storage;
    std::vector<float*> input, output;

    Voice(int rate, int count) : channels(count), storage(2 * count * capacity),
                                 input(count), output(count) {
        for (int c = 0; c < count; ++c) {
            input[c] = storage.data() + c * capacity;
            output[c] = input[c] + count * capacity;
        }
        stretch.configure(count, rate / 20, rate / 100, true);
        stretch.setFormantBase(180.f / rate);
    }
};
}

#define API extern "C" __declspec(dllexport)
API Voice* voice_create(int rate, int channels, int* latency) noexcept {
    try {
        auto v = std::make_unique<Voice>(rate, channels);
        *latency = v->stretch.inputLatency() + v->stretch.outputLatency();
        return v.release();
    } catch (...) { return nullptr; }
}
API void voice_destroy(Voice* v) noexcept { delete v; }
API int voice_process(Voice* v, const float* source, float* result, int frames,
                      float pitch, float formant) noexcept {
    try {
        v->stretch.setTransposeSemitones(pitch);
        v->stretch.setFormantFactor(1.f + formant / 100.f, true);
        while (frames > 0) {
            int n = std::min(frames, int(Voice::capacity));
            for (int i = 0; i < n; ++i)
                for (int c = 0; c < v->channels; ++c)
                    v->input[c][i] = *source++;
            v->stretch.process(v->input, n, v->output, n);
            for (int i = 0; i < n; ++i)
                for (int c = 0; c < v->channels; ++c)
                    *result++ = v->output[c][i];
            frames -= n;
        }
        return 1;
    } catch (...) { return 0; }
}
