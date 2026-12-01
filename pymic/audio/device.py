# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import traceback
from contextlib import contextmanager
import sys

try:
    import sounddevice as sd
except Exception:
    sd = None
import logging


def is_available():
    return sd is not None


@contextmanager
def input_thread():
    """Give a Windows capture thread a COM apartment for WASAPI."""
    if sys.platform != "win32":
        yield
        return
    from ctypes import windll

    ole = windll.ole32
    result = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    already_initialized_in_other_mode = -2147417850  # RPC_E_CHANGED_MODE
    if result < 0 and result != already_initialized_in_other_mode:
        raise OSError(f"CoInitializeEx failed: 0x{result & 0xFFFFFFFF:08x}")
    try:
        yield
    finally:
        if result >= 0:
            ole.CoUninitialize()


def query_hostapis():
    if sd is None:
        return []
    return sd.query_hostapis()


def query_devices():
    if sd is None:
        return []
    return sd.query_devices()


def refresh_devices():
    """Rebuild the PortAudio snapshot after all application streams have closed."""
    if sd is None:
        raise RuntimeError("sounddevice not available")
    with input_thread():
        if sd._initialized:
            sd._terminate()
        sd._initialize()


def query_device(index):
    if sd is None:
        raise RuntimeError("sounddevice not available")
    return sd.query_devices(index)


def get_default_device():
    if sd is None:
        return None
    try:
        default_dev = sd.default.device
        if default_dev is not None:
            try:
                return list(default_dev)
            except Exception:
                try:
                    return [int(default_dev)]
                except Exception:
                    return None
    except Exception:
        return None


def create_input_stream(device, samplerate, channels, dtype, callback):
    if sd is None:
        raise RuntimeError("sounddevice not available")
    return sd.InputStream(
        device=device,
        samplerate=samplerate,
        channels=channels,
        dtype=dtype,
        callback=callback,
    )


def create_stream(device, samplerate, channels, callback):
    if sd is None:
        raise RuntimeError("sounddevice not available")
    host = sd.query_hostapis(sd.query_devices(device[1])["hostapi"])
    options = {}
    if "WASAPI" in host["name"].upper():
        options["extra_settings"] = (None, sd.WasapiSettings(auto_convert=True))
    return sd.Stream(
        **options,
        latency="low",
        device=device,
        samplerate=samplerate,
        channels=channels,
        dtype="float32",
        callback=callback,
    )


def get_audio_devices():
    if sd is None:
        return {"error": "sounddevice not available"}
    try:
        hostapis = sd.query_hostapis()
        devs = sd.query_devices()

        default_dev = get_default_device()

        devices = []
        for i, d in enumerate(devs):
            devices.append(
                {
                    "index": i,
                    "name": d.get("name"),
                    "max_input_channels": d.get("max_input_channels"),
                    "max_output_channels": d.get("max_output_channels"),
                    "default_samplerate": d.get("default_samplerate"),
                }
            )

        hostapi_list = []
        for h in hostapis:
            h_name = h.get("name")
            h_devices = []
            for idx in h.get("devices", []):
                if isinstance(idx, int) and 0 <= idx < len(devices):
                    h_devices.append(devices[idx])
            hostapi_list.append({"name": h_name, "devices": h_devices})

        wasapi_list = [
            h
            for h in hostapi_list
            if isinstance(h.get("name"), str) and "WASAPI" in h.get("name").upper()
        ]
        if not wasapi_list:
            return {"error": "WASAPI host API not available on this system"}

        seen = set()
        wasapi_devices = []
        for h in wasapi_list:
            for d in h.get("devices", []):
                if d and d.get("index") not in seen:
                    seen.add(d.get("index"))
                    wasapi_devices.append(d)

        resp = {
            "devices": wasapi_devices,
            "hostapis": wasapi_list,
            "default_device": default_dev,
        }
        logging.getLogger(__name__).info(
            "Enumerated audio devices: %d devices, default=%s",
            len(wasapi_devices),
            str(default_dev),
        )
        return resp
    except Exception as e:
        logging.getLogger(__name__).exception("Error enumerating audio devices")
        return {"error": str(e), "trace": traceback.format_exc()}
