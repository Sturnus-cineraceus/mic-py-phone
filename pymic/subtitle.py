# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Timestamp formatting and transcript export."""

import json
from dataclasses import asdict


def timestamp(seconds, separator="."):
    seconds, ms = divmod(round(seconds * 1000), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}"


def render_transcript(results, format, timestamps=False):
    if format == "txt":
        return "".join(
            (f"[{timestamp(s.start)} - {timestamp(s.end)}] " if timestamps else "")
            + f"{s.text}\n"
            for s in results
        )
    if format == "json":
        return (
            json.dumps([asdict(s) for s in results], indent=2, ensure_ascii=False)
            + "\n"
        )
    if format == "srt":
        return "\n".join(
            f"{i}\n{timestamp(s.start, ',')} --> {timestamp(s.end, ',')}\n{s.text}\n"
            for i, s in enumerate(results, 1)
        )
    raise ValueError("未対応の保存形式です")
