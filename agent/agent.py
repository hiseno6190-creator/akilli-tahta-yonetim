
import argparse
import json
import logging
import os
import platform
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from agent.identity import get_device_identity
from agent.setup_agent import validate_server_url

from agent.telemetry import collect

AGENT_VERSION = "1.3.0"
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
    """Sunucu ve geçiş aşamasındaki ajan ayarlarını oku."""
    path = Path(config_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Ayar dosyası bulunamadı: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    if not isinstance(config, dict):
        raise ValueError("Ayar dosyasının içeriği geçersiz.")
            saved_mac = config.get("device_mac_address")
    current_mac = get_device_identity()["mac_address"]

    if (
        not isinstance(saved_mac, str)
        or saved_mac.strip().lower() != current_mac.strip().lower()
    ):
        raise ValueError(
            "Ajan ayarları bu tahtaya ait değil. MAC adresi eşleşmedi."
        )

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

    if not 30 <= interval <= 120:
        raise ValueError("Bağlantı aralığı 30–120 saniye olmalıdır.")

    return {
        "server_url": validate_server_url(server_url),
        "agent_token": token,
        "interval_seconds": interval,
    }


def get_mac_address():
    """Yeni kimlik modülünden fiziksel MAC adresini al."""
    identity = get_device_identity()
    return identity["mac_address"]


def get_local_ip(server_url):
    """Sunucuya giden ağ arayüzünün yerel IP adresini bul."""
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
    """Tahtanın kimliğini ve bağlantı bilgilerini sunucuya gönder."""
    identity = get_device_identity()

    data = {
        "device_id": identity["device_id"],
        "mac_address": identity["mac_address"],
        "ip_address": get_local_ip(server_url),
        "operating_system": platform.system(),
        "agent_version": AGENT_VERSION,
        "telemetry": collect(),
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


def poll_operations(server_url, token, device_id):
    if os.getenv("AKILLI_TAHTA_POWER_ENABLED") != "1":
        return

    base = server_url + "/agent/operations/" + device_id

    def post(url):
        req = urllib.request.Request(
            url,
            data=b"",
            headers={"X-Agent-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)

    order = post(base + "/claim")

    if not order:
        return

    commands = (
        {
            "shutdown": ["systemctl", "poweroff"],
            "restart": ["systemctl", "reboot"],
        }
        if os.name != "nt"
        else {
            "shutdown": ["shutdown.exe", "/s", "/t", "10"],
            "restart": ["shutdown.exe", "/r", "/t", "10"],
        }
    )

    command = commands.get(order["action"])

    if not command:
        post(base + f"/{order['id']}/result?state=failed")
        return

    post(base + f"/{order['id']}/result?state=accepted")
    subprocess.run(command, check=True, timeout=20)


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
            result = send_heartbeat(
                config["server_url"],
                config["agent_token"],
            )

            poll_operations(
                config["server_url"],
                config["agent_token"],
                result["device_id"],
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
