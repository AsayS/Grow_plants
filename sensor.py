"""Read temperatures from a DS18B20 connected to a Raspberry Pi's GPIO pins.

Wiring on a Raspberry Pi 4B:

    DS18B20 VDD   ->  pin 1 (3.3 V, never 5 V)
    DS18B20 data  ->  pin 7 (GPIO 4)
    DS18B20 GND   ->  pin 9 (ground)
    4.7 kOhm resistor between VDD and data

The Pi's 1-Wire interface must be on; install.sh turns it on. index.py uses
this file to log the readings. Run it directly to only show them:

    python3 sensor.py
"""

import re
import time
from pathlib import Path

W1_DEVICES = Path("/sys/bus/w1/devices")  # provided by the 1-Wire driver
READ_DELAY = 2  # seconds to wait between readings

# The driver reports thousandths of a degree after a checksum result:
#     50 01 4b 46 7f ff 0c 10 e8 : crc=e8 YES
#     50 01 4b 46 7f ff 0c 10 e8 t=21000
# YES is required because a temperature is printed even if the checksum failed
TEMPERATURE = re.compile(r"YES\n.*t=(-?\d+)")

# A data line stuck at 0 V reads as all zeros, which passes the checksum
ALL_ZEROS = "00 " * 9

POWER_ON_DEFAULT = 85.0  # sent when the sensor has not measured anything yet


def read_temperature():
    """Measure once, which takes about a second, and return (celsius, status).

    celsius is None when there is no valid reading; status then says why.
    """
    if not any(W1_DEVICES.glob("w1_bus_master*")):
        return None, "1-Wire not enabled"

    sensors = sorted(W1_DEVICES.glob("28-*"))  # 28 is the DS18B20's type code
    if not sensors:
        return None, "sensor not detected"

    try:
        data = (sensors[0] / "w1_slave").read_text()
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


def read_temperatures():
    """Yield (celsius, status) forever, also while the sensor is missing."""
    while True:
        yield read_temperature()
        time.sleep(READ_DELAY)


def format_reading(celsius, status):
    """Return a reading as text, or the problem if there is no valid reading."""
    return status if celsius is None else f"{celsius:.2f} °C"


def main():
    for celsius, status in read_temperatures():
        print(format_reading(celsius, status), flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
