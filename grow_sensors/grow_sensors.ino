// Reads every DS18B20 connected to one data pin and prints one line per sensor:
//
//     Sensor 28FF641E8316034C: 21.50
//
// index.py on the Raspberry Pi turns the addresses into sensor 1, 2, 3...
// Sensors are searched for on every pass, so there is no limit set here.
//
// Requires the "OneWire" library by Paul Stoffregen (Arduino Library Manager).

#include <OneWire.h>

// The GPIO that the sensors' data wire (usually yellow) is connected to
const int DATA_PIN = 4;

const byte DS18B20_FAMILY = 0x28;
const byte START_MEASUREMENT = 0x44;
const byte READ_RESULT = 0xBE;

OneWire bus(DATA_PIN);

// Returns false if the sensor did not answer or the data was damaged.
bool readTemperature(const byte address[8], float &celsius) {
  byte data[9];
  if (!bus.reset()) return false;
  bus.select(address);
  bus.write(READ_RESULT);
  bus.read_bytes(data, 9);

  // data[4] is never 0 on a working sensor, but all zeros would pass the CRC
  if (OneWire::crc8(data, 8) != data[8] || data[4] == 0) return false;

  int16_t raw = (data[1] << 8) | data[0];
  celsius = raw / 16.0;
  return true;
}

void setup() {
  Serial.begin(9600);
}

void loop() {
  // Tell all sensors to measure at the same time; this takes up to 750 ms
  bus.reset();
  bus.skip();
  bus.write(START_MEASUREMENT);
  delay(1000);

  bool found = false;
  byte address[8];
  bus.reset_search();
  while (bus.search(address)) {
    if (OneWire::crc8(address, 7) != address[7]) continue;
    if (address[0] != DS18B20_FAMILY) continue;
    found = true;

    float celsius;
    if (!readTemperature(address, celsius)) continue;

    Serial.print("Sensor ");
    for (byte part : address) Serial.printf("%02X", part);
    Serial.printf(": %.2f\n", celsius);
  }

  if (!found) Serial.println("No sensors found");
  delay(1000);
}
