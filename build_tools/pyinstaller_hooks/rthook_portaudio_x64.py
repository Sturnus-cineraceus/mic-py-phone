# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
from pathlib import Path

# This distribution includes the standard x64 PortAudio DLL.
os.environ.pop("SD_ENABLE_ASIO", None)

# User-supplied runtimes live beside the executable in both bundle formats.
_runtime_directory = os.add_dll_directory(str(Path(sys.executable).parent))
