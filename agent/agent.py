
import argparse
import json
import logging
import os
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


def get_default_config_path():
    """İşletim sistemine göre varsayılan ayar dosyasını belirle."""
    if os.name == "nt":
        base_dir = Path(
            os.getenv("PROGRAMDATA", r"C:\ProgramData")
        )
        return base_dir / "AkilliTahtaAgent" / "config.json"

    return Path("/etc/akilli-tahta-agent/config.json")


def load_config(config_path):
    """Sunucu ve ajan anahtarını yerel JSON dosyasından oku."""
    path = Path(config_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Ayar dosyası bulunamadı: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    if not isinstance(config, dict):
        raise ValueError("Ayar dosyasının içeriği geçersiz.")

    server_url = config.get("server_url")
    token = config.get("agent_token")
    interval = config.get("interval_seconds", DEFAULT_INTERVAL)

    if not isinstance(server_url, str) or not server_url.strip():
        raise ValueError("server_url ayarı eksik veya geçersiz.")

    if not isinstance(token, str) or not token.strip():
        raise ValueError("agent_token ayarı eksik veya geçersiz.")

    parsed = urlparse(server_url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Sunucu adresi geçersiz.")

    if isinstance(interval, bool) or not isinstance(interval, int):
        raise ValueError("interval_seconds tam sayı olmalıdır.")

    if interval < 30:
        raise ValueError("Bağlantı aralığı en az 30 saniye olmalıdır.")

    return {
        "server_url": server_url.rstrip("/"),
        "agent_token": token,
        "interval_seconds": interval,
    }


def get_mac_address():
    mac = uuid.getnode()

    if (mac >> 40) & 1:
        raise RuntimeError(
            "Geçerli bir fiziksel MAC adresi bulunamadı."
        )

    return ":".join(
        f"{(mac >> shift) & 0xff:02X}"
        for shift in range(40, -1, -8)
    )


def get_local_ip(server_url):
    parsed = urlparse(server_url)
    host = parsed.hostname

    if not host:
        raise ValueError("Sunucu adresi geçersiz.")

    port = parsed.port or (
        443 if parsed.scheme == "https" else 80
    )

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
        server_url + "/agent/heartbeat",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Agent-Token": token,
        },
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    logging.info(
        "Bağlantı başarılı: %s",
        result.get("tahta", "Tahta")
    )

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Akıllı Tahta Yönetim Ajanı"
    )

    parser.add_argument(
        "--config",
        default=str(get_default_config_path()),
        help="Ajan ayar dosyasının konumu",
    )

    args = parser.parse_args()

    try:
        config = load_config(args.config)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(f"Ajan ayarları okunamadı: {error}")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    logging.info("Akıllı Tahta Ajanı başlatıldı.")
    logging.info("Sürüm: %s", AGENT_VERSION)

    while True:
        try:
            send_heartbeat(
                config["server_url"],
                config["agent_token"],
            )
        except urllib.error.HTTPError as error:
            logging.error(
                "Sunucu HTTP hatası: %s",
                error.code
            )
        except Exception as error:
            logging.error("Bağlantı kurulamadı: %s", error)

        time.sleep(config["interval_seconds"])


if __name__ == "__main__":
    main()
