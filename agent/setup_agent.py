
import getpass
import json
import os
import platform
import subprocess
import sys
import urllib.error
import urllib.request

from pathlib import Path
from urllib.parse import urlparse

from agent.identity import get_device_identity


def get_config_directory():
    if os.name == "nt":
        base = Path(os.getenv("PROGRAMDATA", r"C:\ProgramData"))
        return base / "AkilliTahtaAgent"

    return Path("/etc/akilli-tahta-agent")


def validate_server_url(server_url):
    if not isinstance(server_url, str):
        raise ValueError("Sunucu adresi metin olmalıdır.")

    server_url = server_url.strip()
    parsed = urlparse(server_url)

    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Geçerli bir sunucu adresi girilmelidir.")

    if parsed.scheme == "http" and parsed.hostname not in (
        "127.0.0.1",
        "localhost",
        "::1",
    ):
        raise ValueError("Ağ üzerinden bağlantıda HTTPS kullanılmalıdır.")

    return server_url.rstrip("/")


def request_enrollment(server_url, enrollment_code):
    identity = get_device_identity()

    payload = {
        "mac_address": identity["mac_address"],
        "device_id": identity["device_id"],
        "enrollment_code": enrollment_code,
        "agent_version": "1.5.0",
    }

    body = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        server_url + "/agent/enroll",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        try:
            details = json.loads(error.read().decode("utf-8"))
            message = details.get("detail", str(error))
        except Exception:
            message = str(error)

        raise RuntimeError(f"Kayıt reddedildi: {message}") from error

    token = result.get("agent_token")

    if not isinstance(token, str) or not token:
        raise RuntimeError("Sunucu geçerli ajan anahtarı döndürmedi.")

    return token


def create_config(directory, server_url, token, interval=60):
    directory = Path(directory)

    if not token or not token.strip():
        raise ValueError("Ajan anahtarı boş olamaz.")

    if isinstance(interval, bool) or not isinstance(interval, int):
        raise ValueError("Bağlantı aralığı geçersiz.")

    if not 30 <= interval <= 120:
        raise ValueError("Bağlantı aralığı 30–120 saniye olmalıdır.")

    identity = get_device_identity()

    directory.mkdir(parents=True, exist_ok=True)

    config_path = directory / "config.json"

    config = {
        "server_url": validate_server_url(server_url),
        "agent_token": token.strip(),
        "interval_seconds": interval,
        "device_mac_address": identity["mac_address"],
    }

    # Mevcut ayar dosyasını yanlışlıkla ezme.
    with config_path.open("x", encoding="utf-8") as file:
        json.dump(config, file, indent=2)
        file.write("\n")

    if os.name != "nt":
        os.chmod(directory, 0o700)
        os.chmod(config_path, 0o600)

    return config_path


def secure_windows_permissions(directory):
    if os.name != "nt":
        return

    command = [
        "icacls",
        str(directory),
        "/inheritance:r",
        "/grant:r",
        "*S-1-5-18:(OI)(CI)F",
        "*S-1-5-32-544:(OI)(CI)F",
    ]

    subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
    )


def main():
    print("Akıllı Tahta Güvenli Ajan Kaydı")
    print("--------------------------------")

    if os.name != "nt" and os.geteuid() != 0:
        print("Pardus kaydı yönetici yetkisi gerektirir.")
        sys.exit(1)

    if os.name == "nt" and platform.system() != "Windows":
        print("Windows işletim sistemi doğrulanamadı.")
        sys.exit(1)

    server_url = input("Yönetim sunucusu adresi: ").strip()
    enrollment_code = getpass.getpass(
        "Panelden oluşturulan tek kullanımlık kayıt kodu: "
    ).strip()

    try:
        server_url = validate_server_url(server_url)

        token = request_enrollment(
            server_url,
            enrollment_code,
        )

        config_path = create_config(
            get_config_directory(),
            server_url,
            token,
        )

        if os.name == "nt":
            secure_windows_permissions(config_path.parent)

    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"Kayıt başarısız: {error}")
        sys.exit(1)

    print()
    print("GÜVENLİ AJAN KAYDI BAŞARILI")
    print(f"Ayar dosyası: {config_path}")
    print("Tahtaya özel ajan anahtarı güvenli şekilde kaydedildi.")


if __name__ == "__main__":
    main()
