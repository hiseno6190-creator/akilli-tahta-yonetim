
import json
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
    """Yaygın Linux kablolu ağ arayüzü adlarını tanı."""
    prefixes = (
        "eth",
        "en",
    )

    return name.startswith(prefixes)


def get_physical_mac_address(root="/sys/class/net"):
    """Öncelikle aktif fiziksel Ethernet kartının MAC adresini bul."""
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

    # Kablolu bağlantı varsa öncelik Ethernet kartındadır.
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


def get_or_create_device_id(
    path=None,
    mac_address=None,
):
    """Tahtaya özel UUID oluştur ve MAC değişimini algıla."""
    if path is None:
        path = IDENTITY_FILE
    else:
        path = Path(path)

    if mac_address is None:
        mac_address = get_physical_mac_address()

    mac_address = mac_address.strip().lower()

    if not is_valid_mac(mac_address):
        raise ValueError("Geçersiz fiziksel MAC adresi.")

    try:
        existing = json.loads(
            path.read_text(encoding="utf-8")
        )

        existing_id = existing.get("device_id")
        existing_mac = existing.get("mac_address")

        valid_uuid = (
            str(uuid.UUID(existing_id)) == existing_id
        )

        if valid_uuid and existing_mac == mac_address:
            return existing_id

    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
    ):
        pass

    device_id = str(uuid.uuid4())

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = path.with_suffix(".tmp")

    temporary_path.write_text(
        json.dumps({
            "device_id": device_id,
            "mac_address": mac_address,
        }, indent=2),
        encoding="utf-8",
    )

    if path.parent != Path("."):
        try:
            path.parent.chmod(0o700)
            temporary_path.chmod(0o600)
        except OSError:
            pass

    temporary_path.replace(path)

    return device_id


def get_device_identity(
    path=None,
    root="/sys/class/net",
):
    mac_address = get_physical_mac_address(root)

    device_id = get_or_create_device_id(
        path=path,
        mac_address=mac_address,
    )

    return {
        "device_id": device_id,
        "mac_address": mac_address,
    }
