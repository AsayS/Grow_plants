#!/bin/bash
# Run the temperature logger as a service on a Raspberry Pi: it starts at boot
# and restarts if it fails. Run this from your normal account: bash install.sh
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this without sudo; it asks for your password when needed." >&2
    exit 1
fi

folder="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Turn on the 1-Wire interface, which reads the DS18B20 on GPIO 4 (pin 7)
sudo raspi-config nonint do_onewire 0

# A Pi without a clock battery boots with the wrong time, so the service waits
# up to 2 minutes for network time before it starts logging.
sudo tee /etc/systemd/system/grow-logger.service > /dev/null <<EOF
[Unit]
Description=DS18B20 temperature logger
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=0

[Service]
User=$(id -un)
TimeoutStartSec=180
ExecStartPre=-/usr/bin/timeout 120 /bin/sh -c 'until [ -e /run/systemd/timesync/synchronized ]; do sleep 2; done'
ExecStart=/usr/bin/python3 "$folder/index.py"
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable grow-logger.service

if compgen -G "/sys/bus/w1/devices/w1_bus_master*" > /dev/null; then
    echo "Starting (this can take up to 2 minutes if the clock is not synced yet)..."
    sudo systemctl restart grow-logger.service
    echo "Done."
else
    echo "Almost done. Restart the Pi to turn on 1-Wire:  sudo reboot"
    echo "Logging then starts by itself."
fi

echo "Readings are saved to $folder/temperature_log.csv"
echo "See what it is doing:  journalctl -u grow-logger -f"
