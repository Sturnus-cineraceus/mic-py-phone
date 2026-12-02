# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import os

# This distribution includes the standard x64 PortAudio DLL.
os.environ.pop("SD_ENABLE_ASIO", None)
