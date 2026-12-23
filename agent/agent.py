import argparse
import json
import logging
import platform
import socket
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

AGENT_VERSION = "1.0.0"
DEFAULT_INTERVAL = 60


def get_mac_address():
    mac = uuid.getnode()

    if (mac >> 40) & 1:
        raise RuntimeError("Geçerli bir fiziksel MAC adresi bulunamadı.")

    return ":".join(
        f"{(mac >> shift) & 0xff:02X}"
        for shift in range(40, -1, -8)
    )


def get_local_ip(server_url):
    parsed = urlparse(server_url)
    host = parsed.hostname

    if not host:
        raise ValueError("Sunucu adresi geçersiz.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        sock.connect((host, port))
        return sock.getsockname()[0]
    finally:
        sock.close()


def send_heartbeat(server_url, token):
    data = {
        "mac_address": get_mac_address(),
        "ip_address": get_local_ip(server_url),
        "operating_system": platform.system(),
        "agent_version": AGENT_VERSION,
    }

    body = json.dumps(data).encode("utf-8")

    request = urllib.request.Request(
        server_url.rstrip("/") + "/agent/heartbeat",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Agent-Token": token,
        },
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.loads(response.read().decode("utf-8"))

    logging.info("Bağlantı başarılı: %s", result.get("tahta", "Tahta"))
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Akıllı Tahta Yönetim Ajanı"
    )

    parser.add_argument("--server", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)

    args = parser.parse_args()

    if not args.server.startswith("https://") and not args.server.startswith("http://"):
        parser.error("Sunucu adresi http:// veya https:// ile başlamalı.")

    if args.interval < 30:
        parser.error("Bağlantı aralığı en az 30 saniye olmalıdır.")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    logging.info("Akıllı Tahta Ajanı başlatıldı.")
    logging.info("Sürüm: %s", AGENT_VERSION)

    while True:
        try:
            send_heartbeat(args.server, args.token)
        except urllib.error.HTTPError as error:
            logging.error("Sunucu HTTP hatası: %s", error.code)
        except Exception as error:
            logging.error("Bağlantı kurulamadı: %s", error)

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
