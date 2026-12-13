"""Read DS18B20 temperatures that an ESP32 prints over USB serial.

The ESP32 prints lines such as "Temperature: 21.50°C" at 9600 baud.

Usage:
    python3 index.py                          # find the port automatically
    python3 index.py /dev/cu.usbserial-1130   # use a specific port

Requires pyserial: python3 -m pip install pyserial
"""

import re
import sys
from datetime import datetime

import serial
from serial.tools import list_ports

BAUD = 9600
TIMEOUT_SECONDS = 5

# USB vendor IDs found on ESP32 boards: CH340, CP210x, FTDI, Espressif
ESP32_VENDOR_IDS = {0x1A86, 0x10C4, 0x0403, 0x303A}

TEMPERATURE = re.compile(r"Temperature:\s*(-?\d+(?:\.\d+)?)")

# Values that mean "no real measurement" rather than a temperature
FAULTS = {
    -127.0: "sensor not detected - check wiring and the 4.7k pull-up resistor",
    85.0: "sensor power-on default - no measurement made yet",
}


def find_port():
    """Return the serial port of the first connected ESP32-like board."""
    for port in list_ports.comports():
        if port.vid in ESP32_VENDOR_IDS:
            return port.device
    sys.exit("No ESP32 found. Is it plugged in with a data-capable USB cable?")


def read_temperatures(port):
    """Yield each temperature in °C as the ESP32 reports it.

    Yields None if nothing arrives within TIMEOUT_SECONDS.
    """
    with serial.Serial(port, BAUD, timeout=TIMEOUT_SECONDS) as connection:
        while True:
            line = connection.readline()
            if not line:
                yield None
                continue
            # Boot messages use another baud rate, so ignore undecodable bytes
            match = TEMPERATURE.search(line.decode("utf-8", errors="replace"))
            if match:
                yield float(match.group(1))


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else find_port()
    print(f"Reading from {port} (Ctrl+C to stop)")

    for celsius in read_temperatures(port):
        time = datetime.now().strftime("%H:%M:%S")
        if celsius is None:
            print(f"{time}  no data received from the ESP32")
        elif celsius in FAULTS:
            print(f"{time}  {FAULTS[celsius]}")
        else:
            print(f"{time}  {celsius:.2f} °C")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
    except serial.SerialException as error:
        sys.exit(f"Serial error: {error}")
