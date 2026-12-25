#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."

[[ $EUID == 0 ]] || {
    echo 'sudo ile çalıştırın'
    exit 1
}

apt-get install -y python3 python3-psutil

install -d -m 755 /opt/akilli-tahta/agent

install -m 644 agent/*.py /opt/akilli-tahta/agent/

install -m 644 packaging/akilli-tahta-agent.service /etc/systemd/system/

cd /opt/akilli-tahta

if [[ ! -f /etc/akilli-tahta-agent/config.json ]]; then
    python3 -m agent.setup_agent
fi

systemctl daemon-reload
systemctl enable --now akilli-tahta-agent.service
