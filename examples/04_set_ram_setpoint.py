"""Set a RAM setpoint: uv run python examples/04_set_ram_setpoint.py PORT 200."""

import argparse

from smarttrak import SmartTrak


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
        if mfc.set_setpoint_ram(args.setpoint):
            print(f"RAM setpoint: {mfc.get_setpoint_ram()}")
        else:
            print(
                "Could not send the setpoint command; check the device and connection."
            )
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
