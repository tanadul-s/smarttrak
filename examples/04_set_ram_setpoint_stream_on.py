"""Set a RAM setpoint: uv run python examples/04_set_ram_setpoint_stream_on.py PORT 200."""

import argparse
import sys
from math import isclose
from time import monotonic, sleep

from smarttrak import SmartTrak, StreamMode


def wait_for_setpoint(
    mfc: SmartTrak, target: float, timeout: float = 5.0
) -> tuple[bool, float]:
    """Poll the device without resending the setpoint command."""
    deadline = monotonic() + timeout
    while True:
        actual = mfc.get_setpoint_ram()
        if isclose(actual, target, rel_tol=1e-6, abs_tol=1e-6):
            return True, actual
        remaining = deadline - monotonic()
        if remaining <= 0:
            return False, actual
        sleep(min(0.25, remaining))


def main() -> None:
    parser = argparse.ArgumentParser(description="Set a temporary Smart-Trak setpoint")
    parser.add_argument("port", help="Serial port, e.g. /dev/ttyUSB0 or COM3")
    parser.add_argument(
        "setpoint", type=float, help="Value in the configured flow unit"
    )
    args = parser.parse_args()

    mfc = SmartTrak(args.port)
    mfc.open()
    try:
        print(f"Configured unit: {mfc.get_unit().name}")
        previous_mode = mfc.get_stream_mode()
        print(f"Original stream mode: {previous_mode.value}")
        change_attempted = False
        try:
            if previous_mode != StreamMode.ON:
                change_attempted = True
                if not mfc.set_stream_mode(StreamMode.ON):
                    raise RuntimeError(
                        "Could not send the command to turn streaming on"
                    )
                print("Stream mode: On")

            if not mfc.set_setpoint_ram(args.setpoint):
                raise RuntimeError("Could not send the RAM setpoint command")
            print(f"Requested setpoint: {args.setpoint}")
            confirmed, actual = wait_for_setpoint(mfc, args.setpoint)
            print(f"RAM setpoint: {actual}")
            if confirmed:
                print("RAM setpoint readback matches the requested value.")
            else:
                print(
                    "Readback did not match within 5 seconds; the setting is not confirmed."
                )
        finally:
            if change_attempted:
                original_error = sys.exception()
                try:
                    if not mfc.set_stream_mode(previous_mode):
                        raise RuntimeError(
                            "Could not send the stream mode restore command"
                        )
                    print(f"Stream mode restored: {previous_mode.value}")
                except Exception as restore_error:
                    if original_error is None:
                        raise
                    original_error.add_note(
                        f"Stream mode restoration also failed: {restore_error}"
                    )
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
