
import json
import uuid
from pathlib import Path


def get_physical_mac_address(root="/sys/class/net"):
    """Aktif fiziksel ağ kartının MAC adresini bul."""
    root = Path(root)
    addresses = []

    if not root.exists():
        raise RuntimeError("Ağ arayüzleri bulunamadı.")

    for interface in root.iterdir():
        if interface.name == "lo":
            continue

        if not (interface / "device").exists():
            continue

        try:
            mac = (interface / "address").read_text(
                encoding="utf-8"
            ).strip().lower()

            state = (interface / "operstate").read_text(
                encoding="utf-8"
            ).strip().lower()

            if state != "up":
                continue

            if len(mac.split(":")) != 6:
                continue

            if mac == "00:00:00:00:00:00":
                continue

            addresses.append(mac)

        except OSError:
            continue

    addresses = sorted(set(addresses))

    if len(addresses) != 1:
        raise RuntimeError(
            "Tek bir aktif fiziksel ağ kartı belirlenemedi."
        )

    return addresses[0]


def get_or_create_device_id(path=None, mac_address=None):
    """MAC adresi değişmiş veya klonlanmış kimliği yenile."""
    if path is None:
        path = Path("/var/lib/akilli-tahta-agent/identity.json")
    else:
        path = Path(path)

    if mac_address is None:
        mac_address = get_physical_mac_address()

    mac_address = mac_address.strip().lower()

    try:
        existing = json.loads(path.read_text(encoding="utf-8"))

        if (
            existing.get("mac_address") == mac_address
            and str(uuid.UUID(existing.get("device_id", "")))
            == existing.get("device_id")
        ):
            return existing["device_id"]

    except (OSError, ValueError, TypeError, AttributeError):
        pass

    device_id = str(uuid.uuid4())

    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(".tmp")

    temporary_path.write_text(
        json.dumps({
            "device_id": device_id,
            "mac_address": mac_address,
        }),
        encoding="utf-8",
    )

    temporary_path.replace(path)

    return device_id


def get_device_identity(path=None, root="/sys/class/net"):
    mac_address = get_physical_mac_address(root)

    device_id = get_or_create_device_id(
        path,
        mac_address,
    )

    return {
        "device_id": device_id,
        "mac_address": mac_address,
    }
