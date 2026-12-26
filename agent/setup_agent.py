
import getpass
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from agent.identity import get_device_identity


def get_config_directory():
    """İşletim sistemine göre güvenli ayar klasörünü belirle."""
    if os.name == "nt":
        program_data = Path(
            os.getenv("PROGRAMDATA", r"C:\ProgramData")
        )
        return program_data / "AkilliTahtaAgent"

    return Path("/etc/akilli-tahta-agent")


def validate_server_url(server_url):
    """Sunucu adresini doğrula."""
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
        raise ValueError(
            "Ağ üzerinden bağlantıda HTTPS kullanılmalıdır."
        )

    return server_url.rstrip("/")


def create_config(
    directory,
    server_url,
    token,
    interval=60,
):
    """Tahtaya özel ajan ayar dosyasını oluştur."""
    directory = Path(directory)

    if not token or not token.strip():
        raise ValueError("Ajan anahtarı boş olamaz.")

    if (
        isinstance(interval, bool)
        or not isinstance(interval, int)
        or not 30 <= interval <= 120
    ):
        raise ValueError(
            "Bağlantı aralığı 30–120 saniye olmalıdır."
        )

    server_url = validate_server_url(server_url)
    identity = get_device_identity()

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    config_path = directory / "config.json"

    config = {
        "server_url": server_url,
        "agent_token": token.strip(),
        "interval_seconds": interval,
        "device_mac_address": identity["mac_address"],
    }

    # Var olan ayar dosyasının üzerine yazma.
    with config_path.open("x", encoding="utf-8") as file:
        json.dump(
            config,
            file,
            indent=2,
        )
        file.write("\n")

    if os.name != "nt":
        os.chmod(directory, 0o700)
        os.chmod(config_path, 0o600)

    return config_path


def secure_windows_permissions(directory):
    """Ayar klasörünü SYSTEM ve yöneticilerle sınırla."""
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
    print("Akıllı Tahta Ajanı Kurulumu")
    print("---------------------------")

    if os.name == "nt" and platform.system() != "Windows":
        print("Windows işletim sistemi doğrulanamadı.")
        sys.exit(1)

    if os.name != "nt" and os.geteuid() != 0:
        print("Pardus kurulumu yönetici yetkisi gerektirir.")
        sys.exit(1)

    server_url = input(
        "Yönetim sunucusu adresi: "
    ).strip()

    token = getpass.getpass(
        "Bu tahtaya özel ajan anahtarı: "
    ).strip()

    try:
        config_path = create_config(
            get_config_directory(),
            server_url,
            token,
            60,
        )

        if os.name == "nt":
            secure_windows_permissions(
                config_path.parent
            )

    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"Kurulum başarısız: {error}")
        sys.exit(1)

    print()
    print("Ayar dosyası başarıyla oluşturuldu.")
    print(f"Dosya konumu: {config_path}")
    print("Ajan henüz başlatılmadı.")


if __name__ == "__main__":
    main()
