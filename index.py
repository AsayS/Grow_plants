"""Log DS18B20 temperatures that an ESP32 prints over USB serial.

The ESP32 prints lines such as "Temperature: 21.50°C" at 9600 baud. Once a
minute, the average is appended to temperature_log.csv next to this script:

    timestamp,temperature_c,status
    2026-12-13T22:01:00+00:00,21.48,ok
    2026-12-13T22:02:00+00:00,,sensor not detected

The temperature is left empty when there was no valid reading, so problems show
up as gaps in a chart. The script runs until stopped and reconnects by itself.

Usage:
    python3 index.py                 # find the port automatically
    python3 index.py /dev/ttyUSB0    # use a specific port

Requires pyserial. On a Raspberry Pi, install.sh sets everything up.
"""

import csv
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

LOG_FILE = Path(__file__).resolve().parent / "temperature_log.csv"
LOG_INTERVAL = 60  # seconds covered by each row

BAUD = 9600
READ_TIMEOUT = 5  # seconds to wait for a line
MAX_SILENT_READS = 6  # reopen the port after this many timeouts in a row
RECONNECT_DELAY = 5  # seconds

# USB vendor IDs found on ESP32 boards: CH340, CP210x, FTDI, Espressif
ESP32_VENDOR_IDS = {0x1A86, 0x10C4, 0x0403, 0x303A}

# Two decimals are required so that a cut-off line is not read as a temperature
TEMPERATURE = re.compile(r"Temperature:\s*(-?\d+\.\d{2})")

# Values that mean "no real measurement" rather than a temperature
FAULTS = {
    -127.0: "sensor not detected",
    85.0: "sensor power-on default",
}


def find_port():
    """Return the serial port of the first connected ESP32-like board."""
    for port in list_ports.comports():
        if port.vid in ESP32_VENDOR_IDS:
            return port.device
    raise serial.SerialException("no ESP32 found")


def read_temperatures(port=None):
    """Yield (celsius, status) forever, reconnecting whenever the link fails.

    celsius is None when there is no valid reading; status then says why.
    """
    while True:
        try:
            # Search again on every attempt: the port name can change on replug
            with serial.Serial(port or find_port(), BAUD, timeout=READ_TIMEOUT) as link:
                silent_reads = 0
                while silent_reads < MAX_SILENT_READS:
                    line = link.readline(200)
                    match = TEMPERATURE.search(line.decode("utf-8", errors="replace"))
                    if match:
                        silent_reads = 0
                        celsius = float(match.group(1))
                        if celsius in FAULTS:
                            yield None, FAULTS[celsius]
                        else:
                            yield celsius, "ok"
                    elif not line:
                        silent_reads += 1
                        yield None, "no data from ESP32"
        except (serial.SerialException, OSError):
            yield None, "ESP32 not connected"
            time.sleep(RECONNECT_DELAY)


def append_row(row):
    """Append one row to the log and make sure it reaches the disk."""
    is_new = not LOG_FILE.exists() or LOG_FILE.stat().st_size == 0
    with LOG_FILE.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        if is_new:
            writer.writerow(["timestamp", "temperature_c", "status"])
        writer.writerow(row)
        file.flush()
        os.fsync(file.fileno())


def current_interval():
    """Return the start of the current logging interval as a Unix time."""
    return int(time.time() // LOG_INTERVAL) * LOG_INTERVAL


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else None
    show_readings = sys.stdout.isatty()
    print(f"Logging to {LOG_FILE} every {LOG_INTERVAL} s", flush=True)

    interval = current_interval()
    values = []
    problem = "no data from ESP32"

    for celsius, status in read_temperatures(port):
        # Write the finished interval before counting the new reading
        if current_interval() != interval:
            # The UTC offset keeps timestamps unambiguous when clocks change
            timestamp = datetime.fromtimestamp(interval).astimezone().isoformat()
            if values:
                row = [timestamp, f"{sum(values) / len(values):.2f}", "ok"]
            else:
                row = [timestamp, "", problem]
            append_row(row)
            print("Logged:", *row, flush=True)
            interval = current_interval()
            values = []

        if celsius is None:
            problem = status
        else:
            values.append(celsius)
        if show_readings:
            print(status if celsius is None else f"{celsius:.2f} °C")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
