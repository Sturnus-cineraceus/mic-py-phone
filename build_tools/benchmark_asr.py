# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compare local CTranslate2 models on JSUT WAVs, noise and silence."""

import argparse
from importlib import metadata
import json
from pathlib import Path
import re
import subprocess
import threading
from time import perf_counter
import unicodedata

import numpy as np

from pymic.audio.sources import AudioFileSource
from pymic.transcription.engine import FasterWhisperEngine
from pymic.transcription.worker import TranscriptionWorker


def normalize(text):
    return "".join(
        char
        for char in unicodedata.normalize("NFKC", text)
        if unicodedata.category(char)[0] not in "PZ"
    )


def edits(reference, result):
    row = list(range(len(result) + 1))
    for index, char in enumerate(reference, 1):
        next_row = [index]
        for column, actual in enumerate(result, 1):
            next_row.append(
                min(
                    row[column] + 1,
                    next_row[-1] + 1,
                    row[column - 1] + (char != actual),
                )
            )
        row = next_row
    return row[-1]


class BenchmarkEngine:
    def __init__(self, model):
        self.model = model
        self.seconds = 0.0

    def transcribe(self, samples, language):
        start = perf_counter()
        try:
            yield from self.model.transcribe(samples, language)
        finally:
            self.seconds += perf_counter() - start

    def close(self):
        pass


def evaluate(model, audio, rate):
    measured = BenchmarkEngine(model)
    worker = TranscriptionWorker(lambda: measured, rate)
    start = perf_counter()
    worker.start()
    for index in range(0, len(audio), 1024):
        if not worker.submit(audio[index : index + 1024], wait=True, position=index):
            break
    if not worker.stop(timeout=180):
        worker.stop(cancel=True)
        raise TimeoutError("ASR evaluation exceeded 180 seconds")
    if worker.error:
        raise RuntimeError(worker.error)
    return dict(
        text="".join(segment.text for segment in worker.results),
        seconds=perf_counter() - start,
        inference_seconds=measured.seconds,
        audio_seconds=len(audio) / rate,
        segments=len(worker.results),
        drops=worker.dropped,
    )


def gpu_metrics():
    try:
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--id=0",
                "--query-gpu=utilization.gpu,memory.used",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return [int(value) for value in output.split(",")]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main():
    import psutil

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--gpu-metrics", action="store_true")
    arguments = parser.parse_args()
    reference = dict(
        line.split(":", 1)
        for line in arguments.reference.read_text(encoding="utf-8-sig").splitlines()
        if re.match(r"BASIC5000_\d+:", line)
    )
    files = sorted(
        path
        for path in arguments.samples.glob("*.wav")
        if f"BASIC5000_{path.stem}" in reference
    )
    if not files:
        parser.error("No BASIC5000 WAV files with matching reference lines")
    process = psutil.Process()
    peak_rss = process.memory_info().rss
    gpu = []
    stop = threading.Event()

    def monitor():
        nonlocal peak_rss
        while not stop.is_set():
            peak_rss = max(peak_rss, process.memory_info().rss)
            if arguments.gpu_metrics:
                sample = gpu_metrics()
                if sample:
                    gpu.append(sample)
            stop.wait(0.05 if not arguments.gpu_metrics else 0.35)

    thread = threading.Thread(target=monitor)
    thread.start()
    start = perf_counter()
    cpu = sum(process.cpu_times()[:2])
    try:
        model = FasterWhisperEngine(arguments.model, arguments.device)
        load_seconds = perf_counter() - start
        rows = []
        try:
            rng = np.random.default_rng(728)
            for path in files:
                frames = list(AudioFileSource(path).frames())
                audio = np.concatenate([frame.samples for frame in frames])
                rate = frames[0].samplerate
                target = normalize(reference[f"BASIC5000_{path.stem}"])
                for condition in ("clean", "noise"):
                    signal = audio
                    if condition == "noise":
                        noise = rng.standard_normal(audio.shape).astype(np.float32)
                        amplitude = np.sqrt(np.mean(np.square(audio))) / 10 ** (10 / 20)
                        signal = np.clip(audio + amplitude * noise, -1, 1)
                    row = evaluate(model, signal, rate)
                    result = normalize(row["text"])
                    rows.append(
                        dict(
                            id=path.stem,
                            condition=condition,
                            edits=edits(target, result),
                            characters=len(target),
                            **row,
                        )
                    )
            rows.append(
                dict(
                    id="silence",
                    condition="silence",
                    **evaluate(model, np.zeros(16000 * 8, np.float32), 16000),
                )
            )
        finally:
            model.close()
    finally:
        stop.set()
        thread.join()
    elapsed = perf_counter() - start
    print(
        json.dumps(
            dict(
                engine=metadata.version("faster-whisper"),
                model=arguments.model.name,
                device=arguments.device,
                model_bytes=sum(
                    file.stat().st_size
                    for file in arguments.model.iterdir()
                    if file.is_file()
                ),
                load_seconds=load_seconds,
                peak_rss_mib=peak_rss / 2**20,
                process_cpu_percent=100
                * (sum(process.cpu_times()[:2]) - cpu)
                / elapsed,
                gpu_peak_percent=max((sample[0] for sample in gpu), default=None),
                gpu_peak_device_mib=max((sample[1] for sample in gpu), default=None),
                rows=rows,
            ),
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
