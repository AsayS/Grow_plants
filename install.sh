#!/bin/bash
# Run the temperature logger as a service on a Raspberry Pi: it starts at boot
# and restarts if it fails. Run this from your normal account: bash install.sh
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this without sudo; it asks for your password when needed." >&2
    exit 1
fi

folder="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

sudo apt-get update
sudo apt-get install -y python3-serial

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
SupplementaryGroups=dialout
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
echo "Starting (this can take up to 2 minutes if the clock is not synced yet)..."
sudo systemctl restart grow-logger.service

echo "Done. Readings are saved to $folder/temperature_log.csv"
echo "See what it is doing:  journalctl -u grow-logger -f"
