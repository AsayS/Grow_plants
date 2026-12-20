"""Log temperatures from a DS18B20 on a Raspberry Pi's GPIO pins.

sensor.py reads the sensor; the wiring is described there. Once a minute, this
script appends the average temperature to temperature_log.csv in the same folder:

    timestamp,temperature_c,status
    2026-12-13T22:01:00+00:00,21.48,ok
    2026-12-13T22:02:00+00:00,,sensor not detected

The temperature is left empty when there was no valid reading, so problems show
up as gaps in a chart. The script runs until stopped and recovers by itself.

Usage:
    python3 index.py

install.sh turns on the 1-Wire interface and runs this script at every boot.
"""

import csv
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from sensor import format_reading, read_temperatures

LOG_FILE = Path(__file__).resolve().parent / "temperature_log.csv"
LOG_INTERVAL = 60  # seconds covered by each row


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
    show_readings = sys.stdout.isatty()
    print(f"Logging to {LOG_FILE} every {LOG_INTERVAL} s", flush=True)

    interval = current_interval()
    values = []
    problem = "no reading"

    for celsius, status in read_temperatures():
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
            print(format_reading(celsius, status))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
