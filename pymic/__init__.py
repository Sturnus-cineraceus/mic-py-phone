# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Live Subtitle Generator application entry points."""

__all__ = ["main", "Api"]


def __getattr__(name):
    if name == "main":
        from .app import main

        return main
    if name == "Api":
        from .api import Api

        return Api
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
