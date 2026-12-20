"""Read temperatures from DS18B20 sensors on a Raspberry Pi's GPIO pins.

Wiring on a Raspberry Pi 4B. All sensors share the same three pins:

    DS18B20 VDD   ->  pin 1 (3.3 V, never 5 V)
    DS18B20 data  ->  pin 7 (GPIO 4)
    DS18B20 GND   ->  pin 9 (ground)
    one 4.7 kOhm resistor between VDD and data, however many sensors there are

Sensors are numbered 1, 2, 3... in the order they are first seen. sensors.txt
remembers this with one sensor ID per line: line 1 is sensor 1, and so on. To
renumber sensors, reorder the lines. To replace a broken sensor, write the new
sensor's ID over the old one. SENSOR_NAMES below gives sensors a name.

The Pi's 1-Wire interface must be on; install.sh turns it on. index.py uses
this file to log the readings. Run it directly to only show them:

    python3 sensor.py
"""

import os
import re
import time
from pathlib import Path

# Names of sensor 1, 2, and so on. The rest are called "Sensor 3", "Sensor 4"...
SENSOR_NAMES = ["Incubator", "Big Pot"]

W1_DEVICES = Path("/sys/bus/w1/devices")  # provided by the 1-Wire driver
SENSORS_FILE = Path(__file__).resolve().parent / "sensors.txt"
READ_DELAY = 2  # seconds to wait between readings

# The driver reports thousandths of a degree after a checksum result:
#     50 01 4b 46 7f ff 0c 10 e8 : crc=e8 YES
#     50 01 4b 46 7f ff 0c 10 e8 t=21000
# YES is required because a temperature is printed even if the checksum failed
TEMPERATURE = re.compile(r"YES\n.*t=(-?\d+)")

# A data line stuck at 0 V reads as all zeros, which passes the checksum
ALL_ZEROS = "00 " * 9

POWER_ON_DEFAULT = 85.0  # sent when the sensor has not measured anything yet


def sensor_name(number):
    """Return the name of a sensor; the first sensor is number 1."""
    if number <= len(SENSOR_NAMES):
        return SENSOR_NAMES[number - 1]
    return f"Sensor {number}"


def find_sensors():
    """Return the IDs of all sensors seen so far, starting with sensor 1.

    New sensors are added to sensors.txt. Missing ones stay in the list, so the
    other sensors keep their numbers.
    """
    known = SENSORS_FILE.read_text().split() if SENSORS_FILE.exists() else []
    # 28 is the DS18B20's type code
    connected = sorted(device.name for device in W1_DEVICES.glob("28-*"))
    sensors = list(dict.fromkeys(known + connected))  # without duplicates

    if not set(connected) <= set(known):
        # Swap in a complete file, so that a power cut cannot leave half of one
        temporary = SENSORS_FILE.with_suffix(f".{os.getpid()}.tmp")
        with temporary.open("w") as file:
            file.write("\n".join(sensors) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, SENSORS_FILE)
    return sensors


def read_sensor(sensor):
    """Measure once, which takes about a second, and return (celsius, status).

    celsius is None when there is no valid reading; status then says why.
    """
    if not any(W1_DEVICES.glob("w1_bus_master*")):
        return None, "1-Wire not enabled"

    try:
        data = (W1_DEVICES / sensor / "w1_slave").read_text()
    except OSError:
        data = ""
    # A sensor that was just unplugged stays listed for a while but is silent
    if not data or data.startswith(ALL_ZEROS):
        return None, "sensor not detected"

    match = TEMPERATURE.search(data)
    if not match:
        return None, "corrupted data from sensor"
    celsius = int(match.group(1)) / 1000
    if celsius == POWER_ON_DEFAULT:
        return None, "sensor power-on default"
    return celsius, "ok"


def read_all_temperatures():
    """Yield a list with (celsius, status) for every sensor, forever.

    The list always has sensor 1, even if no sensor was ever connected.
    """
    while True:
        yield [read_sensor(sensor) for sensor in find_sensors() or ["none"]]
        time.sleep(READ_DELAY)


def format_readings(readings):
    """Return the readings as one line of text, with problems in words."""
    return "   ".join(
        f"{sensor_name(number)}: {status if celsius is None else f'{celsius:.2f} °C'}"
        for number, (celsius, status) in enumerate(readings, 1)
    )


def main():
    for readings in read_all_temperatures():
        print(format_readings(readings), flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
