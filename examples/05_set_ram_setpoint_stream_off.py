"""Set a RAM setpoint with streaming off, then restore the previous mode."""

import argparse
import sys
from math import isclose
from time import monotonic, sleep

from smarttrak import SmartTrak, StreamMode


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Set a temporary setpoint with streaming off"
    )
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
            if previous_mode != StreamMode.OFF:
                change_attempted = True
                if not mfc.set_stream_mode(StreamMode.OFF):
                    raise RuntimeError(
                        "Could not send the command to turn streaming off"
                    )
            print("Stream mode: Off")

            if not mfc.set_setpoint_ram(args.setpoint):
                raise RuntimeError("Could not send the RAM setpoint command")
            print(f"Requested setpoint: {args.setpoint}")
            deadline = monotonic() + 5.0
            while True:
                actual = mfc.get_setpoint_ram()
                if isclose(actual, args.setpoint, rel_tol=1e-6, abs_tol=1e-6):
                    print(f"RAM setpoint: {actual}")
                    print("RAM setpoint readback matches the requested value.")
                    break
                remaining = deadline - monotonic()
                if remaining <= 0:
                    print(f"RAM setpoint: {actual}")
                    print(
                        "Readback did not match within 5 seconds; the setting is not confirmed."
                    )
                    break
                sleep(min(0.25, remaining))
        finally:
            if change_attempted:
                original_error = sys.exception()
                try:
                    if not mfc.set_stream_mode(previous_mode):
                        raise RuntimeError(
                            "Could not send the stream mode restore command"
                        )
                except Exception as restore_error:
                    if original_error is None:
                        raise
                    original_error.add_note(
                        f"Stream mode restoration also failed: {restore_error}"
                    )
        print(f"Final stream mode: {previous_mode.value}")
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
