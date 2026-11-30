# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import queue
import threading
from typing import Protocol
import numpy as np


class Sink(Protocol):
    def consume(self, frames: np.ndarray, meta: dict) -> None:
        """Receive an owned float32 block on a sink-specific worker thread."""
        ...


class SinkManager:
    """Dispatch without waiting in the audio callback; drain on unregister."""

    def __init__(self):
        self._sinks = {}
        self._closing = {}
        self._sinks_lock = threading.Lock()
        self._next_sink_id = 1
        self._closed = False

    def register(self, sink_callable, *, policy="drop", maxsize=16, broadcast=True):
        if policy not in ("drop", "block"):
            return {"error": "unknown queue policy"}
        if maxsize < 1:
            return {"error": "sink queue size must be positive"}
        q = queue.Queue(maxsize=maxsize)
        metrics = {"dropped": 0, "processed": 0, "errors": 0}

        def worker():
            while True:
                item = q.get()
                try:
                    if item is None:
                        return
                    if hasattr(sink_callable, "consume"):
                        sink_callable.consume(item, meta={})
                    else:
                        sink_callable(item)
                    metrics["processed"] += 1
                except Exception:
                    metrics["errors"] += 1
                finally:
                    q.task_done()

        thread = threading.Thread(target=worker, daemon=True)
        with self._sinks_lock:
            if self._closed:
                return {"error": "sink manager is closed"}
            sid = self._next_sink_id
            self._next_sink_id += 1
            self._sinks[sid] = {
                "queue": q,
                "thread": thread,
                "metrics": metrics,
                "broadcast": broadcast,
                "close_lock": threading.Lock(),
            }
            thread.start()
        return {"ok": True, "id": sid}

    def unregister(self, sid, *, timeout=5):
        # Removal and dispatch are serialized, so no frames can follow the sentinel.
        with self._sinks_lock:
            info = self._sinks.pop(sid, None)
            if info is not None:
                self._closing[sid] = info
            else:
                info = self._closing.get(sid)
        if info is None:
            return {"error": "not found"}
        q, thread = info["queue"], info["thread"]
        with info["close_lock"]:
            if not info.get("sentinel"):
                try:
                    q.put(None, timeout=timeout)
                    info["sentinel"] = True
                except queue.Full:
                    return {
                        "error": "sink queue did not drain",
                        "metrics": info["metrics"],
                    }
            thread.join(timeout=timeout)
            if thread.is_alive():
                return {"error": "sink worker did not stop", "metrics": info["metrics"]}
        with self._sinks_lock:
            self._closing.pop(sid, None)
        return {"ok": True, "metrics": info["metrics"]}

    def close(self):
        with self._sinks_lock:
            self._closed = True
            ids = self._sinks.keys() | self._closing.keys()
        for sid in ids:
            self.unregister(sid, timeout=None)

    def dispatch(self, frames, *, sid=None):
        if frames is None:
            return
        arr = np.asarray(frames, dtype=np.float32)
        with self._sinks_lock:
            for sink_id, info in self._sinks.items():
                if (sid is not None and sid != sink_id) or (
                    sid is None and not info["broadcast"]
                ):
                    continue
                try:
                    info["queue"].put_nowait(arr.copy())
                except queue.Full:
                    info["metrics"]["dropped"] += 1

    def has_sinks(self):
        with self._sinks_lock:
            return bool(self._sinks)

    def get_metrics(self, sid):
        with self._sinks_lock:
            info = self._sinks.get(sid)
            return (
                {"metrics": dict(info["metrics"])} if info else {"error": "not found"}
            )
