"""Stream flow readings: uv run python examples/03_stream_flow.py PORT."""

import argparse

from smarttrak import SmartTrak


def main() -> None:
    parser = argparse.ArgumentParser(description="Stream Smart-Trak flow readings")
    parser.add_argument("port", help="Serial port, e.g. /dev/ttyUSB0 or COM3")
    args = parser.parse_args()

    mfc = SmartTrak(args.port)
    mfc.open()
    try:
        with mfc.stream_flow() as readings:
            for flow in readings:
                print(flow)
    except KeyboardInterrupt:
        print("\nStopped streaming.")
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
