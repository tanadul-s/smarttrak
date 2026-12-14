# Sierra Smart-Trak

A synchronous Python API for the commands in the supplied Smart-Trak 2 Series 100 document (firmware 2.044). It uses RS-232 at 9600 baud, 8N1, and calculates and checks packet CRCs. Hardware compatibility and CRC coverage for the 2.x command prefix remain to be verified on the instrument.

## Install

```bash
uv sync
```

## Use

```python
from smarttrak import SmartTrak

mfc = SmartTrak("/dev/ttyUSB0")
mfc.open()
try:
    print(mfc.get_version())
    print(mfc.get_flow())
    if mfc.set_setpoint_ram(200):  # Uses the unit configured on the meter.
        print(mfc.get_setpoint_ram())
    else:
        print("Setpoint command was not sent completely")
finally:
    mfc.close()
```

Run the hardware-check examples in order, replacing the port with your own:

```bash
uv run python examples/01_read_firmware.py /dev/ttyUSB0
uv run python examples/02_read_status.py /dev/ttyUSB0
uv run python examples/03_stream_flow.py /dev/ttyUSB0
uv run python examples/04_set_ram_setpoint_stream_on.py /dev/ttyUSB0 200
uv run python examples/05_set_ram_setpoint_stream_off.py /dev/ttyUSB0 200
```

Run the firmware query first to check communication. The status example queries all available getters and prints synchronization events; its flow query selects flow as streaming data if streaming is active. The streaming example changes the stream mode; stop it with Ctrl+C. Both setpoint examples change the active setpoint in RAM and can change physical flow: confirm the gas, unit, full-scale range, and operating conditions first. The `stream_on` and `stream_off` examples select the named mode before setting the RAM setpoint and attempt to restore the previous stream mode afterward. It has not yet been verified on hardware; an earlier attempt to change stream mode on this device did not confirm `Off`. No example writes a setpoint to flash.

The stream context restores the previous stream mode on exit. Selecting flow for streaming changes the selected stream data; the previous data selection is not restored. Use one controller object from one thread at a time. During a managed flow stream, setters can send commands without interrupting the stream. Getters and synchronization remain blocked with `StreamingActiveError`; changing the stream mode is blocked with `StreamCommandWarning` and returns `False`. Use the controller from one thread at a time. Setters return `True` when the serial port reports the complete command written and `False` when blocked or the write fails. A failed write may have sent part of a command, so the device state can be uncertain. `True` does not confirm that the device applied the setting: use a getter to read it back. Invalid input and other communication failures can still raise exceptions. Setters do not automatically read the setting back; in Echo mode documented acknowledgments are consumed. In Echo mode a missing or invalid acknowledgment raises an exception even if the command was written. Outside a managed stream, the controller reads the current mode before each ordinary write. In stream mode, the RAM setpoint setter waits for a `Sinv` response before returning; other write methods do not wait for a stream-mode acknowledgment. In Off mode, the RAM setter waits up to the configured timeout for an optional response before returning, because Off mode may not acknowledge writes. This wait is not confirmation; read the setpoint back. Flow readings and other events received while waiting are skipped, so this is not a lossless stream. If the response times out, the command may still have been applied; read back before retrying. `set_stream_mode()` waits up to the configured timeout for a write response, then reads the mode back. Off mode may not provide a write response. The method raises an error if readback fails or differs, because the command may already have reached the device. A delayed response or another controller changing settings can still make the observed state uncertain; this behavior requires hardware verification.

Setters accept ordinary `int` or `float` values. The values are in the device's configured units, which can be queried with `get_unit()`. Gas selection uses indexes 1–10: the supplied document does not define a fixed mapping from indexes to gas names, so do not assume an index identifies nitrogen without checking the instrument configuration. Check the gas calibration and full-scale range before setting a flow. The library does not enforce a device-specific maximum. `set_setpoint_flash()`, the legacy `set_setpoint_flash_legacy()`, and `set_valve_mode()` write to flash. Sierra recommends the flash/RAM setpoint commands over the legacy setpoint command and newer valve commands over the legacy valve command; the supplied document does not specify the wire commands for newer valve alternatives. Other settings may also be persistent: consult the instrument documentation before changing them. Zeroing requires all flow to be stopped and the unit pressurized with the operating gas.

`sync()` returns ordered `(event_name, value)` pairs through the final `Sync` event. `stream_flow()` yields floats and each read is bounded by the configured timeout. Serial errors, protocol errors, CRC errors, and timeouts are reported as exceptions. Communication can fail while restoring the previous stream mode; in that case the device's mode is unknown and must be checked.

## Tests

```bash
uv run pytest -n auto
```

Tests use a fake serial device, including for every flash-writing command. They never access hardware. Hardware checks should start with read-only queries and must not write to flash.

## Code style

```bash
uv run ruff check .
uv run ruff format --check .
```
