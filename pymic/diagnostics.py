"""Local, bounded asynchronous session journal and lossless float32 audio."""

from datetime import datetime
from pathlib import Path
import json
import logging
import platform
import os
from importlib import metadata as package_metadata
import sys
import queue
import struct
import subprocess
import threading
from time import monotonic
import uuid

import numpy as np
from scipy.io import wavfile

from .settings_manager import write_json_atomic


def now():
    return datetime.now().astimezone().isoformat()


def package_version(name):
    try:
        return package_metadata.version(name)
    except package_metadata.PackageNotFoundError:
        if getattr(sys, "frozen", False):
            try:
                info = json.loads(
                    (Path(sys._MEIPASS) / "build-info.json").read_text(encoding="utf-8")
                )
                return info.get("versions", {}).get(name)
            except (OSError, ValueError):
                pass
        return None


def _engine_versions():
    return {name: package_version(name) for name in ("faster-whisper", "ctranslate2")}


def audio_stats(samples):
    data = np.asarray(samples, dtype=np.float64)
    rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
    return dict(
        rms=rms,
        peak=float(np.max(np.abs(data))) if data.size else 0.0,
        dbfs=20 * float(np.log10(rms)) if rms else None,
        clipping=int(np.count_nonzero(np.abs(data) >= 1)),
    )


class FloatWave:
    """IEEE float WAV, header repaired after every write; bounded below RIFF limit."""

    def __init__(self, path, rate, channels):
        self.file = path.open("w+b")
        self.channels = channels
        self.count = 0
        self.file.write(
            struct.pack(
                "<4sI4s4sIHHIIHH4sI",
                b"RIFF",
                36,
                b"WAVE",
                b"fmt ",
                16,
                3,
                channels,
                rate,
                rate * channels * 4,
                channels * 4,
                32,
                b"data",
                0,
            )
        )

    def write(self, samples):
        self.file.seek(0, 2)
        self.file.write(np.asarray(samples, dtype="<f4").tobytes())
        self.count += len(samples)
        size = self.count * self.channels * 4
        self.file.seek(4)
        self.file.write(struct.pack("<I", 36 + size))
        self.file.seek(40)
        self.file.write(struct.pack("<I", size))
        self.file.flush()

    def close(self):
        self.file.close()


class DiagnosticSession:
    def __init__(self, root, metadata, *, detailed=True, max_bytes=32 * 2**20):
        identity = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        self.path = Path(root) / identity
        self.path.mkdir(parents=True, exist_ok=False)
        (self.path / ".gitignore").write_text("*\n", encoding="utf-8")
        try:
            commit = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                timeout=2,
                stderr=subprocess.DEVNULL,
                text=True,
                cwd=Path(__file__).resolve().parent.parent,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            commit = None
        if getattr(sys, "frozen", False):
            try:
                commit = json.loads(
                    (Path(sys._MEIPASS) / "build-info.json").read_text(encoding="utf-8")
                )["git_commit"]
            except (OSError, ValueError, KeyError):
                commit = None
        self.manifest = dict(
            schema=1,
            id=identity,
            started=now(),
            ended=None,
            state="incomplete",
            application_version="0+" + commit[:12] if commit else "unknown",
            git_commit=commit,
            platform=platform.platform(),
            python=platform.python_version(),
            cpu=platform.processor(),
            logical_cpus=os.cpu_count(),
            engine_runtime=_engine_versions(),
            runtime={
                name: package_version(name)
                for name in ("numpy", "scipy", "webrtcvad-wheels", "pywebview")
            },
            metadata=metadata,
            audio=[],
            detailed=detailed,
            unavailable={
                "device_lost_samples": "PortAudio does not provide a count",
                "external_model_revision": "unknown unless catalog pinned",
            },
        )
        write_json_atomic(self.path / "session.json", self.manifest)
        self.detailed = detailed
        self.error = None
        self.dropped = 0
        self.max_bytes = max_bytes
        self._bytes = 0
        self._lock = threading.Lock()
        self._queue = queue.Queue(maxsize=2048)
        self._streams = {}
        self._checkpoint = 0.0
        self._closed = False
        self._close_lock = threading.Lock()
        self._finalized = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def emit(self, kind, **data):
        event = dict(kind=kind, wall_time=now(), **data)
        # Charge structured payloads too, including text returned by custom engines.
        size = len(json.dumps(event, ensure_ascii=False).encode("utf-8"))
        return self._put(("event", event), size)

    def audio(self, route, samples, rate, position):
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim == 1:
            samples = samples[:, None]
        # Check size before allocating an owned copy in the audio callback.
        size = samples.nbytes
        with self._lock:
            if self._closed or self._bytes + size > self.max_bytes:
                self.dropped += 1
                return False
            try:
                self._queue.put_nowait(
                    (("audio", (route, samples.copy(), rate, position)), size)
                )
                self._bytes += size
                return True
            except queue.Full:
                self.dropped += 1
                return False

    def _put(self, item, size):
        with self._lock:
            if self._closed or self._bytes + size > self.max_bytes:
                self.dropped += 1
                return False
            try:
                self._queue.put_nowait((item, size))
                self._bytes += size
                return True
            except queue.Full:
                self.dropped += 1
                return False

    def _write_audio(self, route, samples, rate, position):
        current = self._streams.get(route)
        if current is not None:
            writer, entry = current
            expected = entry["start_sample"] + writer.count
            if (
                position != expected
                or writer.count + len(samples) > rate * 60
                or (writer.count * samples.shape[1] * 4 + samples.nbytes > 256 * 2**20)
                or entry["rate"] != rate
                or entry["channels"] != samples.shape[1]
            ):
                writer.close()
                current = None
        created = current is None
        if current is None:
            if len(self.manifest["audio"]) >= 100000:
                raise OSError("Audio index limit reached (100000 files)")
            filename = f"audio_{route}_{uuid.uuid4().hex[:12]}.wav"
            entry = dict(
                route=route,
                file=filename,
                rate=rate,
                channels=samples.shape[1],
                start_sample=position,
                samples=0,
                format="IEEE_FLOAT_32",
            )
            writer = FloatWave(self.path / filename, rate, samples.shape[1])
            self.manifest["audio"].append(entry)
            self._streams[route] = writer, entry
        else:
            writer, entry = current
        writer.write(samples)
        entry["samples"] = writer.count
        if created:
            with (self.path / "audio_index.jsonl").open("a", encoding="utf-8") as index:
                index.write(json.dumps(entry) + "\n")
        if route.startswith("u"):
            writer.close()
            self._streams.pop(route, None)
        # Recoverable manifest while a recording is running, including discontinuities.
        if monotonic() - self._checkpoint >= 1:
            write_json_atomic(self.path / "session.json", self.manifest)
            self._checkpoint = monotonic()

    def _run(self):
        try:
            with (
                (self.path / "recognition.jsonl").open(
                    "a", encoding="utf-8"
                ) as journal,
                (self.path / "session.log").open("a", encoding="utf-8") as human,
            ):
                while True:
                    item = self._queue.get()
                    if item is None:
                        break
                    (kind, data), size = item
                    try:
                        if kind == "audio":
                            self._write_audio(*data)
                            if self.detailed:
                                route, samples, rate, position = data
                                row = dict(
                                    kind="audio_level",
                                    wall_time=now(),
                                    route=route,
                                    position=position,
                                    samples=len(samples),
                                    rate=rate,
                                    **audio_stats(samples),
                                )
                                journal.write(
                                    json.dumps(row, ensure_ascii=False, allow_nan=False)
                                    + "\n"
                                )
                                journal.flush()
                        else:
                            if data["kind"] == "source" and (
                                data.get("status") or {}
                            ).get("input_overflow"):
                                self.manifest["timeline_uncertain"] = True
                            journal.write(
                                json.dumps(data, ensure_ascii=False, allow_nan=False)
                                + "\n"
                            )
                            human.write(
                                f"{data['wall_time']} {data['kind']} "
                                + json.dumps(data, ensure_ascii=False)
                                + "\n"
                            )
                            journal.flush()
                            human.flush()
                    except Exception as exc:
                        self._record_error(f"診断データの書き込み ({kind})", exc)
                    finally:
                        with self._lock:
                            self._bytes -= size
        except Exception as exc:
            self._record_error("診断スレッド", exc)
        finally:
            for writer, _ in self._streams.values():
                try:
                    writer.close()
                except Exception as exc:
                    self._record_error("音声ファイルの終了", exc)

    def _record_error(self, location, exc):
        logging.getLogger(__name__).exception("%s に失敗しました", location)
        message = str(exc) or type(exc).__name__
        self.error = self.error or message

    def close(self, state, **summary):
        with self._close_lock:
            if self._finalized:
                return
            self._finalize(state, summary)
            self._finalized = True

    def _finalize(self, state, summary):
        with self._lock:
            self._closed = True
        # Do not wait forever to enqueue a sentinel after writer failure.
        while self._thread.is_alive():
            try:
                self._queue.put(None, timeout=0.1)
                break
            except queue.Full:
                continue
        self._thread.join()
        try:
            export_transcripts(self.path)
        except Exception as exc:
            self._record_error("文字起こし結果の出力", exc)
        self.manifest.update(
            ended=now(),
            state="recording_error" if self.error or self.dropped else state,
            recording_error=self.error,
            recording_dropped=self.dropped,
            **summary,
        )
        try:
            write_json_atomic(self.path / "session.json", self.manifest)
        except Exception as exc:
            self._record_error("マニフェストの保存", exc)


def events(path):
    with (Path(path) / "recognition.jsonl").open(encoding="utf-8") as file:
        for line in file:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue  # A crash may leave a partial last line; retain earlier records.


def timestamp(seconds, separator="."):
    seconds, ms = divmod(round(seconds * 1000), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}"


def export_transcripts(path):
    path = Path(path)
    with (
        (path / "transcript.txt").open("w", encoding="utf-8") as txt,
        (path / "transcript.srt").open("w", encoding="utf-8") as srt,
        (path / "transcript.json").open("w", encoding="utf-8") as js,
    ):
        js.write("[\n")
        index = 0
        for event in events(path):
            if event["kind"] != "result":
                continue
            segment = event["segment"]
            if index:
                js.write(",\n")
            js.write(json.dumps(segment, ensure_ascii=False))
            index += 1
            txt.write(
                f"[{timestamp(segment['start'])} - {timestamp(segment['end'])}] {segment['text']}\n"
            )
            srt.write(
                f"{index}\n{timestamp(segment['start'], ',')} --> {timestamp(segment['end'], ',')}\n{segment['text']}\n\n"
            )
        js.write("\n]\n")


def load_session(path):
    path = Path(path).resolve()
    manifest = json.loads((path / "session.json").read_text(encoding="utf-8"))
    if manifest.get("schema") != 1:
        raise ValueError("未対応のセッション形式です")
    if manifest["state"] in ("incomplete", "recording_error"):
        # Never rewrite an interrupted source session. Reconstruct from durable chunk index.
        index = path / "audio_index.jsonl"
        if index.is_file():
            recovered = []
            for line in index.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                    _, samples = wavfile.read(audio_path(path, entry), mmap=True)
                    entry["samples"] = len(samples)
                    recovered.append(entry)
                except (OSError, ValueError, KeyError):
                    continue
            manifest["audio"] = recovered
            manifest["recovered_read_only"] = True
    return manifest


def audio_path(path, entry):
    root = Path(path).resolve()
    target = (root / entry["file"]).resolve()
    if target.parent != root:
        raise ValueError("セッション外の音声は開けません")
    return target


def read_interval(path, route, start, end):
    """Read a bounded interval; gaps remain silent and are returned explicitly."""
    if start < 0 or end <= start or end - start > 60:
        raise ValueError("再生範囲は 0〜60 秒で指定してください")
    manifest = load_session(path)
    entries = [e for e in manifest["audio"] if e["route"] == route]
    if not entries:
        raise ValueError("この音声経路は保存されていません")
    rate, channels = entries[0]["rate"], entries[0]["channels"]
    begin, finish = round(start * rate), round(end * rate)
    output = np.zeros((finish - begin, channels), np.float32)
    covered = []
    for entry in entries:
        a, b = (
            max(begin, entry["start_sample"]),
            min(finish, entry["start_sample"] + entry["samples"]),
        )
        if a >= b:
            continue
        actual_rate, samples = wavfile.read(audio_path(path, entry), mmap=True)
        if actual_rate != rate:
            raise ValueError("音声のサンプルレートが一致しません")
        samples = samples.reshape(-1, channels)
        output[a - begin : b - begin] = samples[
            a - entry["start_sample"] : b - entry["start_sample"]
        ]
        covered.append([a, b])
    return rate, output, covered
