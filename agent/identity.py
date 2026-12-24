
import json
import os
import re
import uuid
from pathlib import Path


MAC_PATTERN = re.compile(
    r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$"
)


def get_identity_path():
    """Tahtaya ait kalıcı kimlik dosyasının konumu."""
    return Path("/var/lib/akilli-tahta-agent/identity.json")


def get_or_create_device_id(identity_path=None):
    """
    İlk çalışmada benzersiz kimlik oluşturur.
    Sonraki çalışmalarda aynı kimliği kullanır.
    """
    path = Path(identity_path or get_identity_path())

    if path.exists():
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise ValueError("Cihaz kimliği dosyası geçersiz.")

        device_id = data.get("device_id")

        if not isinstance(device_id, str):
            raise ValueError("Cihaz kimliği dosyası geçersiz.")

        try:
            uuid.UUID(device_id)
        except ValueError as error:
            raise ValueError("Cihaz kimliği geçersiz.") from error

        return device_id

    path.parent.mkdir(parents=True, exist_ok=True)

    device_id = str(uuid.uuid4())
    temporary_path = path.with_suffix(".tmp")

    with temporary_path.open("x", encoding="utf-8") as file:
        json.dump({"device_id": device_id}, file)
        file.write("\n")

    os.chmod(temporary_path, 0o600)
    temporary_path.replace(path)

    return device_id


def get_physical_mac_address(net_root=None):
    """
    Linux/Pardus üzerinde fiziksel ağ kartının MAC adresini bulur.
    Sanal kartları ve loopback arayüzünü dikkate almaz.
    Birden fazla aktif fiziksel kart varsa yanlış seçim yapmaz.
    """
    root = Path(net_root or "/sys/class/net")
    physical_interfaces = []

    if not root.is_dir():
        raise RuntimeError("Ağ kartı bilgileri bulunamadı.")

    for interface in root.iterdir():
        if interface.name == "lo":
            continue

        # Fiziksel ağ kartlarında device bağlantısı bulunur.
        if not (interface / "device").exists():
            continue

        try:
            mac_address = (
                interface / "address"
            ).read_text(encoding="utf-8").strip().upper()

            state = (
                interface / "operstate"
            ).read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue

        if not MAC_PATTERN.fullmatch(mac_address):
            continue

        if mac_address == "00:00:00:00:00:00":
            continue

        physical_interfaces.append({
            "mac_address": mac_address,
            "is_up": state == "up",
        })

    if not physical_interfaces:
        raise RuntimeError(
            "Fiziksel ağ kartı bulunamadı."
        )

    active_interfaces = [
        item for item in physical_interfaces
        if item["is_up"]
    ]

    if len(active_interfaces) == 1:
        return active_interfaces[0]["mac_address"]

    if len(active_interfaces) > 1:
        raise RuntimeError(
            "Birden fazla aktif fiziksel ağ kartı bulundu."
        )

    if len(physical_interfaces) == 1:
        return physical_interfaces[0]["mac_address"]

    raise RuntimeError(
        "Birden fazla fiziksel ağ kartı var; "
        "aktif kart belirlenemedi."
    )


def get_device_identity(identity_path=None, net_root=None):
    """
    Tahtanın kalıcı UUID kimliğini ve gerçek MAC adresini birlikte döndürür.
    """
    return {
        "device_id": get_or_create_device_id(identity_path),
        "mac_address": get_physical_mac_address(net_root),
    }
