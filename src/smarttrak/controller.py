"""High-level, synchronous Smart-Trak controller API."""

import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from math import isfinite
from time import monotonic

import serial

from .enums import FlowUnit, StreamMode, ValveMode
from .protocol import (
    CommunicationTimeout,
    ProtocolError,
    SmartTrakError,
    StreamingActiveError,
    build_packet,
    parse_packet,
)


class StreamCommandWarning(UserWarning):
    """A command was blocked because flow streaming is active."""


class SmartTrak:
    """Communicate with one Smart-Trak 2.x device over an RS-232 serial port.

    The object is synchronous and is not safe for concurrent use. Values use the
    unit currently configured on the instrument. Flash-writing methods persist
    settings and should be used deliberately.
    """

    def __init__(self, port: str, *, timeout: float = 1.0):
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.port = port
        self.timeout = timeout
        self._serial: serial.Serial | None = None
        self._streaming = False
        self._receive_fragment = b""
        self._resynchronize = True

    def open(self) -> None:
        """Open the serial connection, if it is not already open."""
        if self._serial is None:
            self._serial = serial.Serial(
                self.port,
                baudrate=9600,
                bytesize=8,
                parity=serial.PARITY_NONE,
                stopbits=1,
                timeout=self.timeout,
                write_timeout=self.timeout,
            )
            self._receive_fragment = b""
            self._resynchronize = True

    def close(self) -> None:
        """Close the serial connection."""
        if self._serial is not None:
            self._serial.close()
            self._serial = None
            self._receive_fragment = b""
            self._resynchronize = True

    def _connection(self) -> serial.Serial:
        if self._serial is None:
            raise RuntimeError("connection is closed; call open() first")
        return self._serial

    def _send(self, command: str, value: str = "") -> None:
        connection = self._connection()
        packet = build_packet(command, value)
        if connection.write(packet) != len(packet):
            raise ProtocolError("serial port did not write the complete packet")

    def _reset_input(self) -> None:
        """Discard queued input; the next bytes might begin mid-packet."""
        self._connection().reset_input_buffer()
        self._receive_fragment = b""
        self._resynchronize = True

    def _read_packet(self, deadline: float) -> tuple[str, str]:
        """Read one packet, retaining incomplete bytes across timeouts."""
        connection = self._connection()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise CommunicationTimeout("timed out waiting for a response")
        previous_timeout = connection.timeout
        try:
            connection.timeout = remaining
            chunk = connection.read_until(b"\r")
        finally:
            connection.timeout = previous_timeout
        packet = self._receive_fragment + chunk
        if not packet.endswith(b"\r"):
            self._receive_fragment = packet
            raise CommunicationTimeout("timed out waiting for a complete response")
        self._receive_fragment = b""
        return parse_packet(packet)

    def _receive(self, deadline: float) -> tuple[str, str]:
        try:
            result = self._read_packet(deadline)
        except ProtocolError as first_error:
            if not self._resynchronize:
                raise
            # A buffer reset or connection mid-stream can leave one packet tail.
            self._resynchronize = False
            try:
                return self._read_packet(deadline)
            except CommunicationTimeout:
                raise first_error from None
        self._resynchronize = False
        return result

    def _read_matching(self, name: str) -> str:
        deadline = monotonic() + self.timeout
        while True:
            response, value = self._receive(deadline)
            if response == name:
                return value

    @staticmethod
    def _block_stream_command(message: str) -> None:
        warnings.warn(f"Command blocked: {message}", StreamCommandWarning, stacklevel=3)
        raise StreamingActiveError(message)

    @staticmethod
    def _warn_blocked_write(message: str) -> None:
        warnings.warn(f"Command blocked: {message}", StreamCommandWarning, stacklevel=3)

    def _send_write(self, name: str, value: str, *, clear_input: bool = True) -> bool:
        try:
            if clear_input:
                self._reset_input()
            self._send("!" + name, value)
        except (serial.SerialException, ProtocolError):
            return False
        return True

    def _query(self, name: str) -> str:
        if self._streaming:
            self._block_stream_command(
                "stop the flow stream before issuing other commands"
            )
        self._reset_input()
        self._send("?" + name)
        return self._read_matching(name)

    def _write(
        self, name: str, value: str = "", *, response: str | None = None
    ) -> bool:
        mode = StreamMode.ON if self._streaming else self.get_stream_mode()
        if not self._send_write(name, value, clear_input=mode != StreamMode.ON):
            return False
        # The device sends Sinv for a Setr write, including in stream mode.
        # Wait before issuing another command so its response is not discarded.
        if response is not None and (
            mode == StreamMode.ECHO or (mode == StreamMode.ON and name == "Setr")
        ):
            self._read_matching(response)
        elif mode == StreamMode.OFF and name == "Setr" and response is not None:
            # Off mode need not respond to writes. Give the device a bounded
            # interval before a subsequent query; readback is still required.
            try:
                self._read_matching(response)
            except CommunicationTimeout:
                pass
        return True

    @staticmethod
    def _number(value: float) -> str:
        if isinstance(value, bool):
            raise TypeError("value must be a non-negative finite number")
        try:
            number = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError("value must be a non-negative finite number") from exc
        if not number.is_finite() or number < 0:
            raise ValueError("value must be a non-negative finite number")
        return format(number, "f")

    @staticmethod
    def _parse_number(value: str) -> float:
        try:
            result = float(value)
        except ValueError as exc:
            raise ProtocolError(f"invalid numeric response: {value!r}") from exc
        if not isfinite(result):
            raise ProtocolError(f"invalid numeric response: {value!r}")
        return result

    def get_flow(self) -> float:
        return self._parse_number(self._query("Flow"))

    def set_flow(self, value: float) -> bool:
        return self._write("Flow", self._number(value), response="Flow")

    def get_setpoint_flash_legacy(self) -> float:
        """Read the legacy setpoint (Sinv)."""
        return self._parse_number(self._query("Sinv"))

    def set_setpoint_flash_legacy(self, value: float) -> bool:
        """Write the legacy flash setpoint; Sierra recommends set_setpoint_flash."""
        return self._write("Sinv", self._number(value), response="Sinv")

    def get_setpoint_flash(self) -> float:
        return self._parse_number(self._query("Setf"))

    def set_setpoint_flash(self, value: float) -> bool:
        """Set the active setpoint and store it in flash."""
        return self._write("Setf", self._number(value), response="Setf")

    def get_setpoint_ram(self) -> float:
        return self._parse_number(self._query("Setr"))

    def set_setpoint_ram(self, value: float) -> bool:
        """Set the active setpoint without writing it to flash."""
        return self._write("Setr", self._number(value), response="Sinv")

    def get_unit(self) -> FlowUnit:
        return self._parse_enum(FlowUnit, self._query("Unti"))

    def set_unit(self, unit: FlowUnit) -> bool:
        return self._write("Unti", str(FlowUnit(unit).value), response="Unti")

    def get_valve_mode(self) -> ValveMode:
        return self._parse_enum(ValveMode, self._query("Vlvi"))

    def set_valve_mode(self, mode: ValveMode) -> bool:
        """Change the valve mode; this legacy command writes to flash."""
        return self._write("Vlvi", str(ValveMode(mode).value), response="Vlvi")

    def get_gas_index(self) -> int:
        value = self._parse_enum_int(self._query("Gasi"))
        if not 1 <= value <= 10:
            raise ProtocolError("gas index outside 1–10")
        return value

    def set_gas_index(self, index: int) -> bool:
        if (
            isinstance(index, bool)
            or not isinstance(index, int)
            or not 1 <= index <= 10
        ):
            raise ValueError("gas index must be an integer from 1 to 10")
        return self._write("Gasi", str(index), response="Gasi")

    @staticmethod
    def _parse_enum_int(value: str) -> int:
        try:
            return int(value)
        except ValueError as exc:
            raise ProtocolError(f"invalid index response: {value!r}") from exc

    @classmethod
    def _parse_enum(cls, enum: type[FlowUnit] | type[ValveMode], value: str):
        try:
            return enum(cls._parse_enum_int(value))
        except ValueError as exc:
            raise ProtocolError(f"unknown {enum.__name__} value: {value!r}") from exc

    def get_stream_mode(self) -> StreamMode:
        value = self._query("Strm")
        try:
            return StreamMode(value)
        except ValueError as exc:
            raise ProtocolError(f"unknown stream mode: {value!r}") from exc

    def set_stream_mode(self, mode: StreamMode) -> bool:
        """Send a mode change and check the mode reported by the device.

        Return False if blocked or the write fails. A readback error raises an
        exception because the mode-change command may already have been sent.
        """
        if self._streaming:
            self._warn_blocked_write("stop the flow stream before changing its mode")
            return False
        mode = StreamMode(mode)
        if not self._send_write("Strm", mode.value):
            return False
        # Off mode may not echo writes. Allow time for any Strm response before
        # querying, so a read command is not sent immediately after the write.
        try:
            self._read_matching("Strm")
        except CommunicationTimeout:
            pass
        actual_mode = self.get_stream_mode()
        if actual_mode != mode:
            raise ProtocolError(
                f"stream mode command was sent, but device reported "
                f"{actual_mode.value!r} instead of {mode.value!r}"
            )
        return True

    def get_version(self) -> str:
        return self._query("Vern")

    def get_serial_number(self) -> str:
        return self._query("Srnm")

    def sync(self) -> list[tuple[str, str]]:
        """Return all sync events, including the final Sync event, in order."""
        if self._streaming:
            self._block_stream_command("stop the flow stream before synchronizing")
        self._reset_input()
        self._send("?Sync")
        deadline = monotonic() + self.timeout
        events = []
        while True:
            event = self._receive(deadline)
            events.append(event)
            if event[0] == "Sync":
                return events

    def zero(self) -> bool:
        """Zero the meter: stop all flow and pressurize it with the operating gas first."""
        return self._write("Zero")

    def reset_zero(self) -> bool:
        return self._write("Rezr", response="Rezr")

    @contextmanager
    def stream_flow(self) -> Iterator[Iterator[float]]:
        """Yield a blocking flow iterator and restore the prior mode on exit."""
        if self._streaming:
            self._block_stream_command("a flow stream is already active")
        previous = self.get_stream_mode()
        mode_change_attempted = False
        try:
            # FLOW selects flow-only output, including when streaming is already on.
            self.get_flow()
            if previous != StreamMode.ON:
                mode_change_attempted = True
                if not self.set_stream_mode(StreamMode.ON):
                    raise SmartTrakError("failed to enable streaming")
            self._streaming = True
            yield self._flow_iterator()
        finally:
            self._streaming = False
            if mode_change_attempted and not self.set_stream_mode(previous):
                raise SmartTrakError("failed to restore the previous stream mode")

    def _flow_iterator(self) -> Iterator[float]:
        while self._streaming:
            yield self._parse_number(self._read_matching("Flow"))
