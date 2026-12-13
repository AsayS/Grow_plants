"""Log temperatures from any number of DS18B20 sensors connected to an ESP32.

The ESP32 runs grow_sensors/grow_sensors.ino and prints one line per sensor,
such as "Sensor 28FF641E8316034C: 21.50", at 9600 baud. Once a minute, each
sensor's average is added to temperature_log.csv next to this script:

    timestamp,status,sensor_1,sensor_2
    2026-12-13T22:01:00+00:00,ok,21.48,22.10
    2026-12-13T22:02:00+00:00,sensor 2 missing,21.50,

Sensors are numbered 1, 2, 3... in the order they are first seen. The numbers
are remembered in sensors.json, so a sensor keeps its number after a restart or
when another one fails. A new sensor gets the next number and a new column.

A temperature is left empty when there was no valid reading, so problems show
up as gaps in a chart. The script runs until stopped and reconnects by itself.

Usage:
    python3 index.py                 # find the port automatically
    python3 index.py /dev/ttyUSB0    # use a specific port

Requires pyserial. On a Raspberry Pi, install.sh sets everything up.
"""

import csv
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

FOLDER = Path(__file__).resolve().parent
LOG_FILE = FOLDER / "temperature_log.csv"
SENSORS_FILE = FOLDER / "sensors.json"
LOG_INTERVAL = 60  # seconds covered by each row

BAUD = 9600
READ_TIMEOUT = 5  # seconds to wait for a line
MAX_SILENT_READS = 6  # reopen the port after this many timeouts in a row
RECONNECT_DELAY = 5  # seconds

# USB vendor IDs found on ESP32 boards: CH340, CP210x, FTDI, Espressif
ESP32_VENDOR_IDS = {0x1A86, 0x10C4, 0x0403, 0x303A}

# The line ending is required so that a cut-off line is not read as a temperature
READING = re.compile(r"Sensor ([0-9A-F]{16}): (-?\d+\.\d{2})\r?\n")

POWER_ON_VALUE = 85.0  # reported by a DS18B20 that has not measured yet


def find_port():
    """Return the serial port of the first connected ESP32-like board."""
    for port in list_ports.comports():
        if port.vid in ESP32_VENDOR_IDS:
            return port.device
    raise serial.SerialException("no ESP32 found")


def is_valid_address(address):
    """Check the address against its built-in checksum (the last byte).

    Without this, one garbled character would look like a new sensor.
    """
    crc = 0
    for byte in bytes.fromhex(address):
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc == 0


def parse_line(line):
    """Return (address, celsius, problem) for one line from the ESP32."""
    text = line.decode("utf-8", errors="replace")
    match = READING.search(text)
    if match and is_valid_address(match.group(1)):
        celsius = float(match.group(2))
        if celsius == POWER_ON_VALUE:
            return match.group(1), None, "no valid readings"
        return match.group(1), celsius, None
    if "No sensors found" in text:
        return None, None, "no sensors detected"
    if not line:
        return None, None, "no data from ESP32"
    return None, None, "unexpected data from ESP32"


def read_sensors(port=None):
    """Yield (address, celsius, problem) forever, reconnecting when needed.

    celsius is None when there is no valid reading; problem then says why.
    """
    while True:
        try:
            # Search again on every attempt: the port name can change on replug
            with serial.Serial(port or find_port(), BAUD, timeout=READ_TIMEOUT) as link:
                silent_reads = 0
                while silent_reads < MAX_SILENT_READS:
                    line = link.readline(200)
                    silent_reads = 0 if line else silent_reads + 1
                    yield parse_line(line)
        except (serial.SerialException, OSError):
            yield None, None, "ESP32 not connected"
            time.sleep(RECONNECT_DELAY)


@contextmanager
def replacing(path):
    """Write a new version of a file, swapping it in only once it is complete."""
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as file:
        yield file
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, path)


def load_sensor_numbers():
    """Return the remembered {address: number} of every sensor seen so far."""
    if SENSORS_FILE.exists():
        return json.loads(SENSORS_FILE.read_text(encoding="utf-8"))
    return {}


def prepare_log(sensor_count):
    """Make sure the log has a column for every sensor and return its columns."""
    columns = []
    if LOG_FILE.exists():
        with LOG_FILE.open(newline="", encoding="utf-8") as file:
            columns = next(csv.reader(file), [])

    logged_sensors = sum(name.startswith("sensor_") for name in columns)
    wanted = ["timestamp", "status"]
    wanted += [f"sensor_{n + 1}" for n in range(max(sensor_count, logged_sensors))]

    # Logs from the single-sensor version become sensor_1
    if "temperature_c" in columns:
        columns = ["sensor_1" if name == "temperature_c" else name for name in columns]
        if "sensor_1" not in wanted:
            wanted.append("sensor_1")

    if columns != wanted:
        with replacing(LOG_FILE) as new_file:
            writer = csv.DictWriter(
                new_file, wanted, extrasaction="ignore", lineterminator="\n"
            )
            writer.writeheader()
            if columns:
                with LOG_FILE.open(newline="", encoding="utf-8") as old_file:
                    next(old_file)
                    # A power cut can leave NUL characters, which csv rejects
                    lines = (line.replace("\0", "") for line in old_file)
                    writer.writerows(csv.DictReader(lines, columns))
    return wanted


def append_row(row, sensor_count):
    """Append one row to the log and make sure it reaches the disk."""
    columns = prepare_log(sensor_count)
    with LOG_FILE.open("a", newline="", encoding="utf-8") as file:
        csv.DictWriter(file, columns, lineterminator="\n").writerow(row)
        file.flush()
        os.fsync(file.fileno())


def make_row(interval, values, sensor_count, problem):
    """Build the log row for one interval from {sensor number: [celsius, ...]}."""
    missing = [n for n in range(1, sensor_count + 1) if n not in values]
    if not values:
        status = problem
    elif missing:
        status = "; ".join(f"sensor {n} missing" for n in missing)
    else:
        status = "ok"

    # The UTC offset keeps timestamps unambiguous when clocks change
    timestamp = datetime.fromtimestamp(interval).astimezone().isoformat()
    row = {"timestamp": timestamp, "status": status}
    for number, readings in sorted(values.items()):
        row[f"sensor_{number}"] = f"{sum(readings) / len(readings):.2f}"
    return row


def current_interval():
    """Return the start of the current logging interval as a Unix time."""
    return int(time.time() // LOG_INTERVAL) * LOG_INTERVAL


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else None
    show_readings = sys.stdout.isatty()
    print(f"Logging to {LOG_FILE} every {LOG_INTERVAL} s", flush=True)

    numbers = load_sensor_numbers()
    interval = current_interval()
    values = {}
    problem = "no data from ESP32"

    for address, celsius, new_problem in read_sensors(port):
        # Write the finished interval before counting the new reading
        if current_interval() != interval:
            row = make_row(interval, values, len(numbers), problem)
            append_row(row, len(numbers))
            print("Logged:", row, flush=True)
            interval = current_interval()
            values = {}

        if address and address not in numbers:
            numbers[address] = len(numbers) + 1
            with replacing(SENSORS_FILE) as file:
                json.dump(numbers, file, indent=2)
            print(f"New sensor {numbers[address]}: {address}", flush=True)

        if celsius is None:
            problem = new_problem
        else:
            values.setdefault(numbers[address], []).append(celsius)

        if show_readings:
            name = f"Sensor {numbers[address]}: " if address else ""
            print(name + (new_problem if celsius is None else f"{celsius:.2f} °C"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
