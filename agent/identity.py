"""Tahtaya özel donanım kimliği yönetimi."""

import json
import os
import re
import uuid

from pathlib import Path


IDENTITY_FILE = Path(
    "/var/lib/akilli-tahta-agent/identity.json"
)

MAC_PATTERN = re.compile(
    r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$"
)


def is_valid_mac(mac_address):
    if not isinstance(mac_address, str):
        return False

    mac_address = mac_address.strip().lower()

    return (
        bool(MAC_PATTERN.fullmatch(mac_address))
        and mac_address != "00:00:00:00:00:00"
    )


def is_wired_interface(name):
    return name.startswith(("eth", "en"))


def get_physical_mac_address(root="/sys/class/net"):
    """Aktif fiziksel Ethernet kartının MAC adresini bul."""
    root = Path(root)

    if not root.exists():
        raise RuntimeError("Ağ arayüzleri bulunamadı.")

    wired = []
    physical = []

    for interface in root.iterdir():
        if interface.name == "lo":
            continue

        if not (interface / "device").exists():
            continue

        try:
            mac = (
                interface / "address"
            ).read_text(encoding="utf-8").strip().lower()

            state = (
                interface / "operstate"
            ).read_text(encoding="utf-8").strip().lower()

            if state != "up" or not is_valid_mac(mac):
                continue

            item = (interface.name, mac)
            physical.append(item)

            if is_wired_interface(interface.name):
                wired.append(item)

        except OSError:
            continue

    candidates = wired if wired else physical

    unique_macs = sorted({
        mac for _, mac in candidates
    })

    if len(unique_macs) != 1:
        raise RuntimeError(
            "Tek bir aktif fiziksel ağ kartı belirlenemedi. "
            "Ağ kartı bağlantılarını kontrol edin."
        )

    return unique_macs[0]


def _save_identity(path, identity):
    """Kimlik dosyasını güvenli izinlerle atomik olarak kaydet."""
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if path.parent != Path("."):
        try:
            path.parent.chmod(0o700)
        except OSError:
            pass

    temporary_path = path.with_name(
        path.name + ".tmp"
    )

    data = json.dumps(
        identity,
        indent=2,
    ) + "\n"

    descriptor = os.open(
        temporary_path,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )

    try:
        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
        ) as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())

        if path.parent != Path("."):
            try:
                temporary_path.chmod(0o600)
            except OSError:
                pass

        temporary_path.replace(path)

    except Exception:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def get_hardware_uuid(path="/sys/class/dmi/id/product_uuid"):
    """Varsa anakart DMI UUID bilgisini okur; klonlanabilir machine-id kullanmaz."""
    try:
        value = Path(path).read_text(encoding="ascii").strip().lower()
        parsed = uuid.UUID(value)
    except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
        return None
    return str(parsed) if parsed.int else None


def _load_or_create_identity(path, mac_address, hardware_uuid=None):
    """MAC + donanım UUID eşleşmesine göre cihaz kimliğini korur veya yeniler."""
    path = Path(path)

    existing = {}

    if path.is_file():
        try:
            loaded = json.loads(
                path.read_text(encoding="utf-8")
            )

            if isinstance(loaded, dict):
                existing = loaded

        except (
            OSError,
            ValueError,
            TypeError,
        ):
            existing = {}

    existing_mac = existing.get("mac_address")
    existing_id = existing.get("device_id")

    try:
        valid_uuid = (
            isinstance(existing_id, str)
            and str(uuid.UUID(existing_id)) == existing_id
        )
    except (ValueError, TypeError, AttributeError):
        valid_uuid = False

    hardware_matches = existing.get("hardware_uuid") == hardware_uuid
    if valid_uuid and existing_mac == mac_address and hardware_matches:
        device_id = existing_id
    else:
        device_id = str(uuid.uuid4())

    identity = {
        "device_id": device_id,
        "mac_address": mac_address,
    }
    if hardware_uuid:
        identity["hardware_uuid"] = hardware_uuid

    _save_identity(path, identity)

    return identity


def get_or_create_device_id(
    path=None,
    mac_address=None,
    hardware_uuid=None,
):
    """Tahtaya özel UUID oluştur veya mevcut UUID'yi döndür."""
    if path is None:
        path = IDENTITY_FILE
    else:
        path = Path(path)

    if mac_address is None:
        mac_address = get_physical_mac_address()

    if not isinstance(mac_address, str):
        raise ValueError("Geçersiz fiziksel MAC adresi.")

    mac_address = mac_address.strip().lower()

    if not is_valid_mac(mac_address):
        raise ValueError("Geçersiz fiziksel MAC adresi.")

    identity = _load_or_create_identity(
        path,
        mac_address,
        hardware_uuid,
    )

    return identity["device_id"]


def get_device_identity(
    path=None,
    root="/sys/class/net",
    hardware_uuid_path=None,
):
    """Tahtanın UUID ve fiziksel MAC adresini döndür."""
    if path is None:
        path = IDENTITY_FILE

    mac_address = get_physical_mac_address(root)

    if hardware_uuid_path is None and str(root) == "/sys/class/net":
        hardware_uuid_path = "/sys/class/dmi/id/product_uuid"
    hardware_uuid = get_hardware_uuid(hardware_uuid_path) if hardware_uuid_path else None
    return _load_or_create_identity(path, mac_address, hardware_uuid)
