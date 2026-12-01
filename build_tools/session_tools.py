# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Replay archived local audio without modifying the source session.

Run: python -m build_tools.session_tools replay SESSION --stage raw|asr|engine --output ROOT
     python -m build_tools.session_tools evaluate SESSION [--reference reference.json]
"""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter

from scipy.io import wavfile

from build_tools.benchmark_asr import normalize, edits
from pymic.session.diagnostics import (
    DiagnosticSession,
    audio_path,
    events,
    load_session,
    read_interval,
)
from pymic.audio.pipeline import BypassPipeline
from pymic.transcription.engine import FasterWhisperEngine
from pymic.transcription.worker import TranscriptionWorker


def replay(
    path, output, stage, *, model=None, device=None, engine_factory=FasterWhisperEngine
):
    path = Path(path).resolve()
    original = load_session(path)
    meta = original["metadata"]
    selected_model, selected_device = (
        model or meta["model_path"],
        device or meta["device"],
    )
    recording = DiagnosticSession(
        output,
        {
            **meta,
            "model_path": str(selected_model),
            "device": selected_device,
            "replay_of": original["id"],
            "replay_stage": stage,
            "original_conditions": meta,
            "overrides": {
                k: {"original": old, "actual": new}
                for k, old, new in [
                    ("model_path", meta["model_path"], str(selected_model)),
                    ("device", meta["device"], selected_device),
                ]
                if old != new
            },
        },
    )
    engine = worker = pipeline = None
    state = "error"
    try:
        engine = engine_factory(selected_model, selected_device)

        def append(segment):
            recording.emit("result", segment=asdict(segment))

        if stage == "engine":
            for event in events(path):
                if event["kind"] != "utterance":
                    continue
                uid = event["utterance_id"]
                count = event["samples"]
                rate, samples, covered = read_interval(path, uid, 0, count / 16000)
                if sum(b - a for a, b in covered) != count:
                    raise ValueError(f"Incomplete utterance audio: {uid}")
                recording.audio(uid, samples, rate, 0)
                recording.emit(
                    "utterance",
                    **{
                        k: v for k, v in event.items() if k not in ("kind", "wall_time")
                    },
                )
                started = perf_counter()
                rows = list(engine.transcribe(samples[:, 0], meta["language"]))
                base = event["asr_start_sample"] / 16000
                for begin, end, text, *language in rows:
                    recording.emit(
                        "result",
                        segment=dict(
                            start=base + max(0, min(begin, count / 16000)),
                            end=base + max(0, min(max(begin, end), count / 16000)),
                            text=text,
                            language=language[0] if language else meta["language"],
                            utterance_id=uid,
                        ),
                    )
                recording.emit(
                    "recognition",
                    utterance_id=uid,
                    inference_seconds=perf_counter() - started,
                    returned_segments=len(rows),
                    info=getattr(engine, "last_info", None),
                    segments=getattr(engine, "last_segments", None),
                )
        else:
            route = "raw" if stage == "raw" else "asr"
            entries = [e for e in original["audio"] if e["route"] == route]
            if not entries:
                raise ValueError("Requested audio route is unavailable")
            rate, channels = entries[0]["rate"], entries[0]["channels"]
            worker = TranscriptionWorker(
                lambda: engine,
                rate,
                meta["language"],
                diagnostics=recording,
                on_result=append,
            )
            if stage == "raw":
                pipeline = BypassPipeline(rate, channels, meta["settings"])
                pipeline.start()
            worker.start()
            if stage == "raw":
                # Preserve original block boundaries for stateful DSP and resampling.
                for event in events(path):
                    if event["kind"] == "dsp_settings":
                        pipeline.apply_settings(event["settings"])
                        recording.emit(
                            "dsp_settings",
                            **{
                                k: v
                                for k, v in event.items()
                                if k not in ("kind", "wall_time")
                            },
                        )
                        continue
                    if event["kind"] != "source":
                        continue
                    pos, count = event["position"], event["samples"]
                    _, samples, covered = read_interval(
                        path, route, pos / rate, (pos + count) / rate
                    )
                    if sum(b - a for a, b in covered) != count:
                        raise ValueError(f"Incomplete raw audio at sample {pos}")
                    processed = pipeline.process_frame(samples)
                    recording.audio("raw", samples, rate, pos)
                    recording.audio("processed", processed, rate, pos)
                    recording.emit(
                        "source",
                        **{
                            k: v
                            for k, v in event.items()
                            if k not in ("kind", "wall_time")
                        },
                    )
                    worker.submit(processed, position=pos, wait=True)
            else:
                for entry in entries:
                    actual_rate, audio = wavfile.read(
                        audio_path(path, entry), mmap=True
                    )
                    if actual_rate != rate:
                        raise ValueError("Sample rate changed within route")
                    for offset in range(0, len(audio), 1024):
                        worker.submit(
                            audio[offset : offset + 1024],
                            position=entry["start_sample"] + offset,
                            wait=True,
                        )
            worker.stop()
            if worker.error:
                raise RuntimeError(worker.error)
        state = "stopped"
    finally:
        if worker:
            worker.stop(cancel=state == "error")
        elif engine:
            engine.close()
        if pipeline:
            pipeline.stop()
        recording.close(state)
    return recording.path


def evaluate(path, reference=None):
    manifest = load_session(path)
    segments, inference, gaps = [], 0.0, 0
    utterance_end = 0.0
    inference_audio = 0.0
    for event in events(path):
        if event["kind"] == "result":
            segments.append(event["segment"])
        elif event["kind"] == "utterance":
            utterance_end = max(
                utterance_end, (event["asr_start_sample"] + event["samples"]) / 16000
            )
            inference_audio += event["samples"] / 16000
        elif event["kind"] == "recognition":
            inference += event.get("inference_seconds", 0)
        elif event["kind"] == "input_gap":
            gaps += max(0, event["missing_samples"])
    audio = [e for e in manifest["audio"] if e["route"] in ("raw", "asr")]
    duration = max(
        ((e["start_sample"] + e["samples"]) / e["rate"] for e in audio),
        default=utterance_end,
    )
    result = dict(
        recognition_segments=len(segments),
        inference_seconds=inference,
        inference_audio_seconds=inference_audio,
        audio_seconds=duration,
        input_gap_samples=gaps,
        input_dropped_blocks=manifest.get("input_dropped", 0),
        recording_dropped=manifest.get("recording_dropped", 0),
    )
    if duration:
        result["realtime_factor"] = inference / duration
    if reference is not None:
        if (
            reference.get("schema") != 1
            or reference.get("session_id") != manifest["id"]
        ):
            raise ValueError("Reference schema/session_id mismatch")
        truth = reference["speech"]
        previous = 0
        for interval in truth:
            if not previous <= interval["start"] < interval["end"] <= duration:
                raise ValueError(
                    "Reference intervals must be ordered, disjoint and within audio"
                )
            previous = interval["end"]
        target = normalize("".join(row["text"] for row in truth))
        scored = (
            segments
            if reference.get("complete")
            else [
                s
                for s in segments
                if any(
                    min(s["end"], r["end"]) > max(s["start"], r["start"]) for r in truth
                )
            ]
        )
        if target:
            result["cer"] = edits(
                target, normalize("".join(s["text"] for s in scored))
            ) / len(target)

        def overlaps(a, b):
            return min(a["end"], b["end"]) > max(a["start"], b["start"])

        result["missed_speech"] = sum(
            not any(overlaps(row, s) for s in segments) for row in truth
        )
        # Unannotated time is only non-speech if the annotation is declared complete.
        if reference.get("complete"):
            nonspeech = duration - sum(row["end"] - row["start"] for row in truth)
            false = sum(not any(overlaps(s, row) for row in truth) for s in segments)
            result["nonspeech_recognitions"] = false
            if nonspeech > 0:
                result["nonspeech_recognitions_per_minute"] = false * 60 / nonspeech
        errors = []
        for row in truth:
            matches = [s for s in segments if overlaps(row, s)]
            if matches:
                errors.append(
                    dict(
                        start_error=min(s["start"] for s in matches) - row["start"],
                        end_error=max(s["end"] for s in matches) - row["end"],
                    )
                )
        result["boundary_errors_seconds"] = errors
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("replay")
    rep.add_argument("session", type=Path)
    rep.add_argument("--stage", choices=["raw", "asr", "engine"], required=True)
    rep.add_argument("--output", type=Path, required=True)
    rep.add_argument("--model")
    rep.add_argument("--device", choices=["cpu", "cuda"])
    ev = sub.add_parser("evaluate")
    ev.add_argument("session", type=Path)
    ev.add_argument("--reference", type=Path)
    args = parser.parse_args()
    if args.command == "replay":
        print(
            replay(
                args.session,
                args.output,
                args.stage,
                model=args.model,
                device=args.device,
            )
        )
    else:
        reference = (
            json.loads(args.reference.read_text(encoding="utf-8"))
            if args.reference
            else None
        )
        print(
            json.dumps(evaluate(args.session, reference), ensure_ascii=False, indent=2)
        )


if __name__ == "__main__":
    main()
