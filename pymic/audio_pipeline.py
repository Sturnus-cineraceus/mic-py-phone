# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compatibility entry point for the standalone audio stream."""

if __package__:
    from .audio.legacy_cli import NoiseGate, main, run_stream
else:
    from audio.legacy_cli import NoiseGate, main, run_stream

__all__ = ["NoiseGate", "run_stream"]

if __name__ == "__main__":
    main()
