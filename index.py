"""Log temperatures from DS18B20 sensors on a Raspberry Pi's GPIO pins.

sensor.py reads and names the sensors; the wiring is described there. Once a
minute, this script appends each sensor's average temperature to
temperature_log.csv in the same folder:

    timestamp,status,Incubator,Big Pot
    2026-12-20T12:00:00+00:00,ok,21.48,22.10
    2026-12-20T12:01:00+00:00,Big Pot: sensor not detected,21.50,

A temperature is left empty when there was no valid reading, so problems show
up as gaps in a chart. A new sensor gets a new column at the end. The script
runs until stopped and recovers by itself.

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

from sensor import format_readings, read_all_temperatures, sensor_name

LOG_FILE = Path(__file__).resolve().parent / "temperature_log.csv"
LOG_INTERVAL = 60  # seconds covered by each row

# Columns of logs made when only one sensor was supported
OLD_COLUMNS = ["timestamp", "temperature_c", "status"]


def prepare_log(sensor_count):
    """Make sure the log has a column for every sensor, keeping all its rows."""
    columns = []
    if LOG_FILE.exists():
        with LOG_FILE.open(newline="", encoding="utf-8") as file:
            columns = next(csv.reader(file), [])
    is_old = columns == OLD_COLUMNS

    # Sensor 1 is always the third column, sensor 2 the fourth, and so on
    logged_sensors = 1 if is_old else max(len(columns) - 2, 0)
    numbers = range(1, max(sensor_count, logged_sensors) + 1)
    wanted = ["timestamp", "status"] + [sensor_name(number) for number in numbers]
    if columns == wanted:
        return

    # Swap in a complete file, so that a power cut cannot damage the log
    temporary = LOG_FILE.with_suffix(".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as new_file:
        writer = csv.writer(new_file, lineterminator="\n")
        writer.writerow(wanted)
        if columns:
            with LOG_FILE.open(newline="", encoding="utf-8") as file:
                # A power cut can leave zero bytes behind, which csv rejects
                rows = csv.reader(line.replace("\0", "") for line in file)
                next(rows)  # skip the old column names
                for row in rows:
                    if is_old and len(row) == 3:
                        timestamp, celsius, status = row
                        row = [timestamp, status, celsius]
                    if row:
                        writer.writerow(row + [""] * (len(wanted) - len(row)))
        new_file.flush()
        os.fsync(new_file.fileno())
    os.replace(temporary, LOG_FILE)


def append_row(row):
    """Append one row to the log and make sure it reaches the disk."""
    with LOG_FILE.open("a", newline="", encoding="utf-8") as file:
        csv.writer(file, lineterminator="\n").writerow(row)
        file.flush()
        os.fsync(file.fileno())


def summarize(samples):
    """Return the status and each sensor's average temperature as text.

    samples is a list of what read_all_temperatures() gave, oldest first.
    """
    problems = []
    averages = []
    for index in range(len(samples[-1])):
        # A sensor that was just added is missing from the earlier samples
        readings = [sample[index] for sample in samples if index < len(sample)]
        values = [celsius for celsius, _ in readings if celsius is not None]
        if values:
            averages.append(f"{sum(values) / len(values):.2f}")
        else:
            averages.append("")
            problems.append(f"{sensor_name(index + 1)}: {readings[-1][1]}")
    return " / ".join(problems) or "ok", averages


def current_interval():
    """Return the start of the current logging interval as a Unix time."""
    return int(time.time() // LOG_INTERVAL) * LOG_INTERVAL


def main():
    show_readings = sys.stdout.isatty()
    print(f"Logging to {LOG_FILE} every {LOG_INTERVAL} s", flush=True)

    interval = current_interval()
    samples = []

    for readings in read_all_temperatures():
        # Write the finished interval before counting the new readings
        if current_interval() != interval:
            if samples:
                # The UTC offset keeps timestamps unambiguous when clocks change
                timestamp = datetime.fromtimestamp(interval).astimezone().isoformat()
                status, averages = summarize(samples)
                prepare_log(len(averages))
                append_row([timestamp, status, *averages])
                print("Logged:", timestamp, status, *averages, flush=True)
            interval = current_interval()
            samples = []

        samples.append(readings)
        if show_readings:
            print(format_readings(readings))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
