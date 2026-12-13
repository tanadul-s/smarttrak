"""Read device information and flow: uv run python examples/02_read_status.py PORT."""

import argparse

from smarttrak import SmartTrak


def main() -> None:
    parser = argparse.ArgumentParser(description="Read a Smart-Trak controller")
    parser.add_argument("port", help="Serial port, e.g. /dev/ttyUSB0 or COM3")
    args = parser.parse_args()

    mfc = SmartTrak(args.port, timeout=5.0)
    mfc.open()
    try:
        print(f"Firmware: {mfc.get_version()}")
        print(f"Serial number: {mfc.get_serial_number()}")
        print(f"Unit: {mfc.get_unit().name}")
        print(f"Gas index: {mfc.get_gas_index()}")
        print(f"Stream mode: {mfc.get_stream_mode().value}")
        print(f"Valve mode: {mfc.get_valve_mode().name}")
        print(f"Flow: {mfc.get_flow()}")
        print(f"Legacy setpoint (Sinv): {mfc.get_setpoint_flash_legacy()}")
        print(f"RAM setpoint: {mfc.get_setpoint_ram()}")
        print(f"Flash setpoint: {mfc.get_setpoint_flash()}")

        print("\nSynchronization events (name: value):")
        for name, value in mfc.sync():
            print(f"  {name}: {value}")
    finally:
        mfc.close()


if __name__ == "__main__":
    main()
