"""Check communication: uv run python examples/01_read_firmware.py PORT."""

import argparse

from smarttrak import SmartTrak


def main() -> None:
    parser = argparse.ArgumentParser(description="Read Smart-Trak firmware version")
    parser.add_argument("port", help="Serial port, e.g. /dev/ttyUSB0 or COM3")
    args = parser.parse_args()

    mfc = SmartTrak(args.port, timeout=5.0)
    mfc.open()
    try:
        print(f"Firmware: {mfc.get_version()}")
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
