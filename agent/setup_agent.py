
import argparse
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


def prepare_existing_config(directory=None):
def prepare_existing_config(directory=None):
    """
    Mevcut ayarın fiziksel MAC ve varsa cihaz UUID
    kimliğiyle eşleşmesini kontrol et.
    """
    directory = Path(directory or get_config_directory())
    config_path = directory / "config.json"

    if not config_path.is_file():
        return "missing"

    try:
        with config_path.open("r", encoding="utf-8") as file:
            config = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            "Mevcut ajan ayarı okunamadı. "
            "Güvenlik nedeniyle otomatik silinmedi."
        ) from error

    if not isinstance(config, dict):
        raise RuntimeError(
            "Mevcut ajan ayarı geçersiz. "
            "Güvenlik nedeniyle otomatik silinmedi."
        )

    identity = get_device_identity()

    saved_mac = config.get("device_mac_address")
    saved_device_id = config.get("device_id")

    mac_matches = (
        isinstance(saved_mac, str)
        and saved_mac.strip().lower()
        == identity["mac_address"].strip().lower()
    )

    # Eski sürüm ayarlarında device_id bulunmayabilir.
    # Bunları load_config aşamasında yükselteceğiz.
    device_id_matches = (
        saved_device_id is None
        or saved_device_id == identity["device_id"]
    )

    if mac_matches and device_id_matches:
        return "matching"

    config_path.unlink()
    return "removed_stale"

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

    if os.name != "nt":
        os.chmod(directory, 0o700)

    config_path = directory / "config.json"

    config = {
        "server_url": validate_server_url(server_url),
        "agent_token": token.strip(),
        "interval_seconds": interval,
        "device_mac_address": identity["mac_address"],
    }

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    file_mode = 0o600 if os.name != "nt" else 0o666

    descriptor = os.open(config_path, flags, file_mode)

    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(config, file, indent=2)
            file.write("\n")
    except Exception:
        try:
            config_path.unlink()
        except OSError:
            pass
        raise

    if os.name != "nt":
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
    parser = argparse.ArgumentParser(
        description="Akıllı Tahta Güvenli Ajan Kaydı"
    )

    parser.add_argument(
        "--prepare-install",
        action="store_true",
        help="Mevcut ayarın bu tahtaya ait olduğunu kontrol et.",
    )

    args = parser.parse_args()

    if args.prepare_install:
        try:
            result = prepare_existing_config()
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Güvenlik kontrolü başarısız: {error}")
            return 2

        if result == "matching":
            print("Mevcut ajan ayarı bu MAC adresiyle eşleşiyor.")
            return 0

        if result == "removed_stale":
            print("Eski tahtaya ait ajan ayarı silindi.")
        else:
            print("Bu tahta için henüz ajan ayarı bulunmuyor.")

        return 1

    print("Akıllı Tahta Güvenli Ajan Kaydı")
    print("--------------------------------")

    if os.name != "nt" and os.geteuid() != 0:
        print("Pardus kaydı yönetici yetkisi gerektirir.")
        return 1

    if os.name == "nt" and platform.system() != "Windows":
        print("Windows işletim sistemi doğrulanamadı.")
        return 1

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
        return 1

    print()
    print("GÜVENLİ AJAN KAYDI BAŞARILI")
    print(f"Ayar dosyası: {config_path}")
    print("Tahtaya özel ajan anahtarı güvenli şekilde kaydedildi.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
