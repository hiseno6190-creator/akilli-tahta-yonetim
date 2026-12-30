"""Tahtaya özel donanım ve kriptografik kimlik yönetimi."""

import base64
import json
import os
import re
import uuid

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)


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


def _generate_key_pair():
    """Yeni Ed25519 özel ve açık anahtar çiftini üret."""
    private_key = Ed25519PrivateKey.generate()

    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )

    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    return (
        base64.b64encode(private_bytes).decode("ascii"),
        base64.b64encode(public_bytes).decode("ascii"),
    )


def _valid_key_pair(private_key_b64, public_key_b64):
    """Kaydedilmiş anahtarların birbirine ait olduğunu doğrula."""
    try:
        private_bytes = base64.b64decode(
            private_key_b64,
            validate=True,
        )

        public_bytes = base64.b64decode(
            public_key_b64,
            validate=True,
        )

        private_key = Ed25519PrivateKey.from_private_bytes(
            private_bytes
        )

        calculated_public = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )

        return (
            len(private_bytes) == 32
            and len(public_bytes) == 32
            and calculated_public == public_bytes
        )

    except (
        ValueError,
        TypeError,
        base64.binascii.Error,
    ):
        return False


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


def _load_or_create_identity(path, mac_address):
    """UUID ve tahtaya özel anahtar çiftini yükle veya üret."""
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

    same_device = (
        valid_uuid
        and existing_mac == mac_address
    )

    if same_device:
        private_key_b64 = existing.get("private_key")
        public_key_b64 = existing.get("public_key")

        if _valid_key_pair(
            private_key_b64,
            public_key_b64,
        ):
            return {
                "device_id": existing_id,
                "mac_address": mac_address,
                "public_key": public_key_b64,
            }

        # Eski UUID korunur; eksik veya bozuk anahtar çifti
        # bu tahtada yeniden oluşturulur.
        device_id = existing_id

    else:
        # MAC değişmişse veya imajda kimlik yoksa yeni kimlik.
        device_id = str(uuid.uuid4())

    private_key_b64, public_key_b64 = _generate_key_pair()

    saved_identity = {
        "device_id": device_id,
        "mac_address": mac_address,
        "private_key": private_key_b64,
        "public_key": public_key_b64,
    }

    _save_identity(path, saved_identity)

    return {
        "device_id": device_id,
        "mac_address": mac_address,
        "public_key": public_key_b64,
    }


def get_or_create_device_id(
    path=None,
    mac_address=None,
):
    """Tahtaya özel UUID oluştur veya mevcut UUID'yi döndür."""
    if path is None:
        path = IDENTITY_FILE
    else:
        path = Path(path)

    if mac_address is None:
        mac_address = get_physical_mac_address()

    mac_address = mac_address.strip().lower()

    if not is_valid_mac(mac_address):
        raise ValueError("Geçersiz fiziksel MAC adresi.")

    identity = _load_or_create_identity(
        path,
        mac_address,
    )

    return identity["device_id"]


def get_device_identity(
    path=None,
    root="/sys/class/net",
):
    """UUID, MAC ve tahtaya özel açık anahtarı döndür."""
    if path is None:
        path = IDENTITY_FILE

    mac_address = get_physical_mac_address(root)

    return _load_or_create_identity(
        path,
        mac_address,
    )
