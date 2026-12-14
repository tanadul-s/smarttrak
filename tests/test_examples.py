"""Tests for the hardware examples without connecting to a device."""

import importlib.util
from pathlib import Path


def load_setpoint_example():
    path = (
        Path(__file__).resolve().parents[1]
        / "examples/04_set_ram_setpoint_stream_on.py"
    )
    spec = importlib.util.spec_from_file_location("setpoint_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SetpointReader:
    def __init__(self, values):
        self.values = iter(values)
        self.reads = 0

    def get_setpoint_ram(self):
        self.reads += 1
        return next(self.values)


def test_setpoint_example_waits_for_readback(monkeypatch):
    example = load_setpoint_example()
    monkeypatch.setattr(example, "sleep", lambda _: None)
    device = SetpointReader([0.0, 0.0, 200.0])
    assert example.wait_for_setpoint(device, 200.0) == (True, 200.0)
    assert device.reads == 3


def test_setpoint_example_reports_unconfirmed_readback():
    example = load_setpoint_example()
    device = SetpointReader([0.0])
    assert example.wait_for_setpoint(device, 200.0, timeout=0) == (False, 0.0)


def load_stream_off_example():
    path = (
        Path(__file__).resolve().parents[1]
        / "examples/05_set_ram_setpoint_stream_off.py"
    )
    spec = importlib.util.spec_from_file_location("stream_off_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_stream_off_example_restores_mode(monkeypatch, capsys):
    from smarttrak import FlowUnit, StreamMode

    example = load_stream_off_example()

    class Device:
        def __init__(self, port):
            self.actions = []
            self.mode = StreamMode.ON

        def open(self):
            self.actions.append("open")

        def close(self):
            self.actions.append("close")

        def get_unit(self):
            return FlowUnit.SCC_PER_MINUTE

        def get_stream_mode(self):
            return self.mode

        def set_stream_mode(self, mode):
            self.actions.append(mode)
            self.mode = mode
            return True

        def set_setpoint_ram(self, value):
            assert self.mode == StreamMode.OFF
            self.actions.append(value)
            return True

        def get_setpoint_ram(self):
            return 200.0

    device = Device("test")
    monkeypatch.setattr(example, "SmartTrak", lambda port: device)
    monkeypatch.setattr(example.sys, "argv", ["example", "test", "200"])
    example.main()
    assert device.actions == ["open", StreamMode.OFF, 200.0, StreamMode.ON, "close"]
    assert capsys.readouterr().out.splitlines() == [
        "Configured unit: SCC_PER_MINUTE",
        "Original stream mode: On",
        "Stream mode: Off",
        "Requested setpoint: 200.0",
        "RAM setpoint: 200.0",
        "RAM setpoint readback matches the requested value.",
        "Final stream mode: On",
    ]


def test_stream_on_example_restores_mode(monkeypatch, capsys):
    from smarttrak import FlowUnit, StreamMode

    example = load_setpoint_example()

    class Device:
        def __init__(self):
            self.actions = []
            self.mode = StreamMode.OFF

        def open(self):
            self.actions.append("open")

        def close(self):
            self.actions.append("close")

        def get_unit(self):
            return FlowUnit.SCC_PER_MINUTE

        def get_stream_mode(self):
            return self.mode

        def set_stream_mode(self, mode):
            self.actions.append(mode)
            self.mode = mode
            return True

        def set_setpoint_ram(self, value):
            assert self.mode == StreamMode.ON
            self.actions.append(value)
            return True

        def get_setpoint_ram(self):
            return 200.0

    device = Device()
    monkeypatch.setattr(example, "SmartTrak", lambda port: device)
    monkeypatch.setattr(example.sys, "argv", ["example", "test", "200"])
    example.main()
    assert device.actions == ["open", StreamMode.ON, 200.0, StreamMode.OFF, "close"]
    assert capsys.readouterr().out.splitlines() == [
        "Configured unit: SCC_PER_MINUTE",
        "Original stream mode: Off",
        "Stream mode: On",
        "Requested setpoint: 200.0",
        "RAM setpoint: 200.0",
        "RAM setpoint readback matches the requested value.",
        "Final stream mode: Off",
    ]
