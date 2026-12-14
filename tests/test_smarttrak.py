from collections import deque

import pytest
import serial

from smarttrak import (
    CommunicationTimeout,
    CRCError,
    FlowUnit,
    ProtocolError,
    SmartTrak,
    SmartTrakError,
    StreamCommandWarning,
    StreamingActiveError,
    StreamMode,
    ValveMode,
)
from smarttrak.protocol import build_packet, calculate_crc, parse_packet


def response(name, value=""):
    body = (name + value).encode("ascii")
    return body + calculate_crc(body).to_bytes(2, "big") + b"\r"


class FakeSerial:
    def __init__(self, *args, **kwargs):
        self.timeout = kwargs["timeout"]
        self.writes = []
        self.pending = deque()
        self.mode = StreamMode.OFF
        self.closed = False
        self.values = {
            "Flow": "123.45",
            "Sinv": "5.0",
            "Setf": "10.0",
            "Setr": "20.0",
            "Unti": "2",
            "Vlvi": "1",
            "Gasi": "1",
            "Vern": "2.044",
            "Srnm": "12345",
        }

    def reset_input_buffer(self):
        self.pending.clear()

    def write(self, packet):
        self.writes.append(packet)
        text = packet[:-3].decode("ascii")
        command, name, value = text[0], text[1:5], text[5:]
        if command == "?":
            if name == "Sync":
                self.pending.extend(
                    [response("Vern", "2.044"), response("Gasi", "1"), response("Sync")]
                )
            else:
                result = self.mode.value if name == "Strm" else self.values[name]
                self.pending.append(response(name, result))
        elif name == "Strm":
            self.mode = StreamMode(value)
        elif self.mode == StreamMode.ECHO and name != "Zero":
            self.pending.append(response("Sinv" if name == "Setr" else name, value))
        elif self.mode == StreamMode.ON and name == "Setr":
            self.pending.append(response("Sinv", value))
        return len(packet)

    def read_until(self, terminator):
        if self.pending:
            return self.pending.popleft()
        if self.mode == StreamMode.ON:
            return response("Flow", self.values["Flow"])
        return b""

    def close(self):
        self.closed = True


@pytest.fixture
def device(monkeypatch):
    monkeypatch.setattr("smarttrak.controller.serial.Serial", FakeSerial)
    mfc = SmartTrak("test")
    mfc.open()
    try:
        yield mfc
    finally:
        mfc.close()


def test_crc_published_example():
    assert calculate_crc(b"Sinv2.000") == 0x8F55
    assert b"Sinv2.000" + calculate_crc(b"Sinv2.000").to_bytes(
        2, "big"
    ) + b"\r" == bytes.fromhex("53 69 6e 76 32 2e 30 30 30 8f 55 0d")


def test_crc_forbids_delimiters():
    for n in range(1000):
        crc = calculate_crc(str(n).encode()).to_bytes(2, "big")
        assert not any(byte in (0, 13) for byte in crc)


def test_packet_validation():
    packet = response("Flow", "1.5")
    assert parse_packet(packet) == ("Flow", "1.5")
    with pytest.raises(CRCError):
        parse_packet(packet[:-3] + b"\xff\xff\r")
    with pytest.raises(ProtocolError):
        parse_packet(b"Flow")
    with pytest.raises(ValueError):
        build_packet("!Setr", "1" * 20)
    with pytest.raises(ValueError):
        build_packet("!Setr", "1\r")


@pytest.mark.parametrize(
    ("method", "command", "result"),
    [
        ("get_flow", "Flow", 123.45),
        ("get_setpoint_flash_legacy", "Sinv", 5.0),
        ("get_setpoint_flash", "Setf", 10.0),
        ("get_setpoint_ram", "Setr", 20.0),
        ("get_unit", "Unti", FlowUnit.SCC_PER_MINUTE),
        ("get_valve_mode", "Vlvi", ValveMode.AUTOMATIC),
        ("get_gas_index", "Gasi", 1),
        ("get_stream_mode", "Strm", StreamMode.OFF),
        ("get_version", "Vern", "2.044"),
        ("get_serial_number", "Srnm", "12345"),
    ],
)
def test_getters(device, method, command, result):
    assert getattr(device, method)() == result
    assert device._serial.writes[-1] == build_packet("?" + command)


@pytest.mark.parametrize(
    ("method", "value", "command", "wire_value"),
    [
        ("set_flow", 12.5, "Flow", "12.5"),
        ("set_setpoint_flash_legacy", 1, "Sinv", "1"),
        ("set_setpoint_flash", 200.0, "Setf", "200.0"),
        ("set_setpoint_ram", 200, "Setr", "200"),
        ("set_unit", FlowUnit.SCC_PER_MINUTE, "Unti", "2"),
        ("set_valve_mode", ValveMode.CLOSED, "Vlvi", "2"),
        ("set_gas_index", 10, "Gasi", "10"),
    ],
)
@pytest.mark.parametrize("mode", [StreamMode.OFF, StreamMode.ECHO])
def test_setters(device, method, value, command, wire_value, mode):
    device._serial.mode = mode
    assert getattr(device, method)(value) is True
    assert device._serial.writes[-1] == build_packet("!" + command, wire_value)


def test_commands_without_values(device):
    device.zero()
    assert device._serial.writes[-1] == build_packet("!Zero")
    device.reset_zero()
    assert device._serial.writes[-1] == build_packet("!Rezr")
    assert device.sync() == [("Vern", "2.044"), ("Gasi", "1"), ("Sync", "")]
    assert device._serial.writes[-1] == build_packet("?Sync")


def test_stream_mode(device):
    assert device.set_stream_mode(StreamMode.ECHO) is True
    assert device._serial.writes[-2:] == [
        build_packet("!Strm", "Echo"),
        build_packet("?Strm"),
    ]
    assert device.get_stream_mode() == StreamMode.ECHO


@pytest.mark.parametrize("previous", list(StreamMode))
def test_stream_restores_previous_mode(device, previous):
    device._serial.mode = previous
    with device.stream_flow() as readings:
        assert next(readings) == 123.45
        with (
            pytest.warns(StreamCommandWarning, match="Command blocked"),
            pytest.raises(StreamingActiveError),
        ):
            device.get_flow()
    assert device._serial.mode == previous
    if previous == StreamMode.ON:
        assert not any(packet.startswith(b"!Strm") for packet in device._serial.writes)
    else:
        assert device._serial.writes[-2:] == [
            build_packet("!Strm", previous.value),
            build_packet("?Strm"),
        ]


def test_stream_restores_after_exception(device):
    device._serial.mode = StreamMode.ECHO
    with pytest.raises(RuntimeError, match="test error"), device.stream_flow():
        raise RuntimeError("test error")
    assert device._serial.mode == StreamMode.ECHO


def test_response_errors(device):
    device._serial.read_until = lambda _: b""
    with pytest.raises(CommunicationTimeout):
        device.get_flow()
    device._serial.read_until = lambda _: response("Flow", "not-a-number")
    with pytest.raises(ProtocolError):
        device.get_flow()
    device._serial.read_until = lambda _: response("Flow", "1e999")
    with pytest.raises(ProtocolError):
        device.get_flow()


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf")])
def test_invalid_setpoint(device, value):
    with pytest.raises(ValueError):
        device.set_setpoint_ram(value)
    assert device._serial.writes == []


def test_invalid_index(device):
    with pytest.raises(ValueError):
        device.set_gas_index(11)
    assert device._serial.writes == []


def test_connection_lifecycle(monkeypatch):
    monkeypatch.setattr("smarttrak.controller.serial.Serial", FakeSerial)
    mfc = SmartTrak("test")
    with pytest.raises(RuntimeError):
        mfc.get_flow()
    mfc.open()
    connection = mfc._serial
    mfc.close()
    assert connection.closed


def test_boolean_setpoint_is_not_numeric(device):
    with pytest.raises(TypeError):
        device.set_setpoint_ram(True)
    assert device._serial.writes == []


@pytest.mark.parametrize("operation", ["query", "sync"])
def test_read_commands_raise_during_stream(device, operation):
    with device.stream_flow():
        before = list(device._serial.writes)
        command = {"query": device.get_version, "sync": device.sync}[operation]
        with (
            pytest.warns(StreamCommandWarning, match="Command blocked"),
            pytest.raises(StreamingActiveError),
        ):
            command()
        assert device._serial.writes == before


def test_changing_mode_warns_and_returns_false_during_stream(device):
    with device.stream_flow() as readings:
        before = list(device._serial.writes)
        with pytest.warns(StreamCommandWarning, match="Command blocked"):
            assert device.set_stream_mode(StreamMode.OFF) is False
        assert device._serial.writes == before
        assert next(readings) == 123.45


def test_write_when_device_is_already_streaming(device):
    device._serial.mode = StreamMode.ON
    assert device.set_setpoint_ram(200) is True
    assert device._serial.writes == [
        build_packet("?Strm"),
        build_packet("!Setr", "200"),
    ]


def test_write_during_stream_waits_for_response_and_continues(device):
    with device.stream_flow() as readings:
        connection = device._serial
        connection.pending.append(response("Flow", "201"))
        before = list(connection.writes)
        assert device.set_setpoint_ram(200) is True
        assert connection.writes[len(before) :] == [build_packet("!Setr", "200")]
        assert next(readings) == 123.45


def test_ram_write_stream_timeout_is_reported_after_sending(device):
    device._serial.mode = StreamMode.ON
    original_write = device._serial.write
    original_read = device._serial.read_until

    def write_without_ack(packet):
        result = original_write(packet)
        if packet.startswith(b"!Setr"):
            device._serial.pending.clear()
        return result

    device._serial.write = write_without_ack
    device._serial.read_until = lambda end: (
        original_read(end) if device._serial.pending else b""
    )
    with pytest.raises(CommunicationTimeout):
        device.set_setpoint_ram(200)
    assert device._serial.writes[-1] == build_packet("!Setr", "200")


@pytest.mark.parametrize("failure", ["short", "exception"])
def test_failed_write_returns_false(device, failure):
    original_write = device._serial.write

    def failed_write(packet):
        if packet.startswith(b"?Strm"):
            return original_write(packet)
        if failure == "exception":
            raise serial.SerialException("port disconnected")
        return len(packet) - 1

    device._serial.write = failed_write
    assert device.set_setpoint_ram(200) is False


def test_failed_stream_mode_write_returns_false(device):
    device._serial.write = lambda packet: 0
    assert device.set_stream_mode(StreamMode.ON) is False


def test_echo_timeout_raises_after_command_was_sent(device):
    device._serial.mode = StreamMode.ECHO
    original_read = device._serial.read_until
    device._serial.read_until = lambda _: (
        original_read(_) if device._serial.pending else b""
    )
    original_write = device._serial.write

    def write_without_ack(packet):
        result = original_write(packet)
        if packet.startswith(b"!Setr"):
            device._serial.pending.clear()
        return result

    device._serial.write = write_without_ack
    with pytest.raises(CommunicationTimeout):
        device.set_setpoint_ram(200)
    assert device._serial.writes[-1] == build_packet("!Setr", "200")


def test_stream_reports_failed_mode_restoration(device):
    with pytest.raises(SmartTrakError, match="failed to restore"), device.stream_flow():
        device._serial.write = lambda packet: 0


def test_query_recovers_when_reset_cuts_stream_packet(device):
    connection = device._serial
    original_write = connection.write

    def write_with_in_flight_packet_tail(packet):
        result = original_write(packet)
        connection.pending.appendleft(b"packet-tail\r")
        return result

    connection.write = write_with_in_flight_packet_tail
    assert device.get_version() == "2.044"


def test_partial_frame_survives_timeout(device):
    packet = response("Flow", "123.45")
    chunks = deque([packet[:5], packet[5:]])
    device._serial.read_until = lambda _: chunks.popleft()

    with pytest.raises(CommunicationTimeout):
        device._read_matching("Flow")
    assert device._read_matching("Flow") == "123.45"


def test_invalid_first_packet_is_reported_when_no_valid_packet_follows(device):
    packet = response("Flow", "123.45")
    chunks = deque([packet[:-3] + b"\xff\xff\r", b""])
    device._serial.read_until = lambda _: chunks.popleft()
    with pytest.raises(CRCError):
        device.get_flow()


def test_corrupt_packet_after_synchronization_raises_crc_error(device):
    packet = response("Flow", "123.45")
    chunks = deque([packet, packet[:-3] + b"\xff\xff\r"])
    device._serial.read_until = lambda _: chunks.popleft()
    assert device._read_matching("Flow") == "123.45"
    with pytest.raises(CRCError):
        device._read_matching("Flow")


def test_setter_checks_actual_mode_each_time(device):
    assert device.get_stream_mode() == StreamMode.OFF
    device._serial.mode = StreamMode.ON
    assert device.set_setpoint_ram(200) is True
    assert device._serial.writes[-2:] == [
        build_packet("?Strm"),
        build_packet("!Setr", "200"),
    ]


def test_mode_change_requires_matching_readback(device):
    original_write = device._serial.write

    def ignore_mode_change(packet):
        if packet.startswith(b"!Strm"):
            device._serial.writes.append(packet)
            return len(packet)
        return original_write(packet)

    device._serial.write = ignore_mode_change
    with pytest.raises(ProtocolError, match="device reported"):
        device.set_stream_mode(StreamMode.ECHO)
    assert device._serial.writes == [
        build_packet("!Strm", "Echo"),
        build_packet("?Strm"),
    ]


def test_mode_change_timeout_after_write_is_not_reported_as_false(device):
    original_write = device._serial.write

    def drop_mode_query_response(packet):
        result = original_write(packet)
        if packet.startswith(b"?Strm"):
            device._serial.pending.clear()
        return result

    device._serial.write = drop_mode_query_response
    with pytest.raises(CommunicationTimeout):
        device.set_stream_mode(StreamMode.ECHO)
    assert device._serial.writes == [
        build_packet("!Strm", "Echo"),
        build_packet("?Strm"),
    ]


def test_mode_readback_ignores_interleaved_flow_packets(device):
    original_write = device._serial.write

    def interleave_flow(packet):
        result = original_write(packet)
        if packet.startswith(b"?Strm"):
            device._serial.pending.appendleft(response("Flow", "123.45"))
        return result

    device._serial.write = interleave_flow
    assert device.set_stream_mode(StreamMode.ON) is True
    assert device._serial.mode == StreamMode.ON


def test_mode_write_response_is_read_before_query(device):
    connection = device._serial
    connection.mode = StreamMode.ON
    original_write = connection.write
    original_read = connection.read_until
    actions = []

    def delayed_mode_change(packet):
        if packet.startswith(b"!StrmOff"):
            actions.append("write mode")
            connection.writes.append(packet)
            connection.pending.append(response("Strm", "Off"))
            return len(packet)
        if packet.startswith(b"?Strm"):
            actions.append("query mode")
        return original_write(packet)

    def read_mode_response(terminator):
        packet = original_read(terminator)
        if packet == response("Strm", "Off") and connection.mode == StreamMode.ON:
            actions.append("receive write response")
            connection.mode = StreamMode.OFF
        return packet

    connection.write = delayed_mode_change
    connection.read_until = read_mode_response
    assert device.set_stream_mode(StreamMode.OFF) is True
    assert actions == ["write mode", "receive write response", "query mode"]


def test_mode_readback_still_runs_without_write_response(device):
    assert device.set_stream_mode(StreamMode.OFF) is True
    assert device._serial.writes == [
        build_packet("!Strm", "Off"),
        build_packet("?Strm"),
    ]


def test_ram_write_off_waits_for_possible_response_before_next_query(device):
    connection = device._serial
    original_write = connection.write
    original_read = connection.read_until
    actions = []
    ram_write_sent = False

    def track_write(packet):
        nonlocal ram_write_sent
        if packet.startswith(b"!Setr"):
            actions.append("write setpoint")
            ram_write_sent = True
        elif packet.startswith(b"?Setr"):
            actions.append("query setpoint")
        return original_write(packet)

    def track_read(terminator):
        packet = original_read(terminator)
        if ram_write_sent and not packet:
            actions.append("wait for possible response")
        return packet

    connection.write = track_write
    connection.read_until = track_read
    assert device.set_setpoint_ram(200) is True
    device.get_setpoint_ram()
    assert actions == ["write setpoint", "wait for possible response", "query setpoint"]


def test_ram_write_off_accepts_a_write_response(device):
    original_write = device._serial.write

    def write_with_response(packet):
        result = original_write(packet)
        if packet.startswith(b"!Setr"):
            device._serial.pending.append(response("Sinv", "200"))
        return result

    device._serial.write = write_with_response
    assert device.set_setpoint_ram(200) is True
    assert not device._serial.pending
