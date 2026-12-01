# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest.mock import Mock, call

import numpy as np
import pytest

from pymic.api import Api
from pymic.audio.bypass import BypassController, CallbackMetrics
from pymic.desktop.controls import DesktopControls
from pymic.desktop.hotkeys import ACTIONS, WindowsHotkeys, parse_shortcut
from pymic.audio.sinks import SinkManager


def test_desktop_configuration_rejects_semantic_shortcut_duplicate(tmp_path):
    desktop = DesktopControls(Mock(), Mock(), tmp_path / "desktop.json")
    bindings = dict.fromkeys(ACTIONS, "")
    bindings.update(mute="ctrl+alt+m", record="ALT+CTRL+M")
    with pytest.raises(ValueError, match="重複"):
        desktop._validate(dict(close_to_tray=True, shortcuts=bindings))
    assert parse_shortcut(" Shift + Ctrl + F9 ") == (6, 0x78)
    with pytest.raises(ValueError, match="F12"):
        parse_shortcut("Ctrl+F12")


def test_native_registration_retains_unchanged_bindings_and_releases_others(
    monkeypatch,
):
    user32 = Mock()
    user32.PeekMessageW.return_value = 0
    user32.RegisterHotKey.return_value = True
    monkeypatch.setattr(
        "pymic.desktop.hotkeys.ctypes.WinDLL", Mock(return_value=user32), raising=False
    )
    hotkeys = WindowsHotkeys()
    hotkeys.configure({"mute": "Ctrl+M", "record": "Ctrl+R"})
    hotkeys.configure({"mute": "CTRL+M", "window": "Ctrl+W"})
    assert user32.RegisterHotKey.call_count == 3
    user32.UnregisterHotKey.assert_called_once_with(None, 3)
    hotkeys.close()
    assert user32.UnregisterHotKey.call_count == 3


def test_closing_hides_only_with_reachable_tray(tmp_path):
    window = Mock()
    desktop = DesktopControls(Mock(), window, tmp_path / "desktop.json")
    desktop.close_to_tray = True
    desktop.tray_ready = True
    assert desktop.on_closing() is False
    assert desktop.commands.get_nowait() == "hide"
    desktop.tray_ready = False
    assert desktop.on_closing() is True
    assert desktop.stopping.is_set()


def test_duplex_mono_to_stereo_mute_and_status(monkeypatch):
    manager = SinkManager()
    controller = BypassController(manager, lambda: {})
    callback = None
    stream = Mock(active=True)
    stream.start.return_value = None
    monkeypatch.setattr(
        "pymic.audio.device.query_device",
        lambda index: dict(
            hostapi=1,
            default_samplerate=48000,
            max_input_channels=1,
            max_output_channels=2,
        ),
    )

    def create(**kwargs):
        nonlocal callback
        callback = kwargs["callback"]
        assert kwargs["channels"] == (1, 2)
        return stream

    monkeypatch.setattr("pymic.audio.device.create_stream", create)
    assert controller.start(10, 11) == {"running": True}
    samples = np.full((480, 1), 0.4, dtype=np.float32)
    output = np.empty((480, 2), dtype=np.float32)
    status = Mock(
        input_overflow=True,
        input_underflow=False,
        output_overflow=False,
        output_underflow=True,
    )
    callback(samples, output, 480, None, status)
    np.testing.assert_allclose(output, 0.4)
    controller.muted = True
    received = []
    controller.attach_source(received.append)
    callback(samples, output, 480, None, None)
    assert np.count_nonzero(output) == 0
    np.testing.assert_allclose(received[0].samples, samples)
    controller.muted = False
    peak = np.ones_like(samples)
    callback(peak, output, len(peak), None, None)
    np.testing.assert_array_equal(output, np.ones_like(output))
    diagnostics = controller.metrics.snapshot()
    assert diagnostics["callbacks"] == 3
    assert diagnostics["input_overflow"] == diagnostics["output_underflow"] == 1
    stream.active = False
    assert not controller.check_stream()
    assert controller.stop() == {"running": False}
    stream.close.assert_called_once()
    manager.close()


def test_callback_history_is_bounded():
    metrics = CallbackMetrics()
    for index in range(5000):
        metrics.record(900 if index == 0 else 200, 250, None)
    assert len(metrics.samples) == 4096
    assert metrics.snapshot()["over_deadline"] == 1
    assert metrics.snapshot()["max_ms"] == 0.0009


def test_exit_stops_audio_before_waiting_for_workers():
    api = Mock()
    Api._close(api)
    assert api.mock_calls == [
        call._transcription.begin_close(),
        call.stop_bypass(),
        call.stop_record(),
        call._transcription.close(),
        call._recorder.close(),
        call._sink_mgr.close(),
        call._subtitles.close(),
    ]
