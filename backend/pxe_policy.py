"""PXE açılışında tahta kimliği ve imajlama yetkisi kontrolü."""

import re
from dataclasses import dataclass

from device_policy import is_agentless_registered_device, is_verified_pardus_device


ACTIVE_PXE_STATES = {"authorized", "booting"}
MAC_PATTERN = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


@dataclass(frozen=True)
class PxeAuthorization:
    allowed: bool
    reason: str
    mac_address: str | None = None
    deployment_id: str | None = None
    image_id: str | None = None


def normalize_mac(value):
    """MAC adresini standart büyük harfli biçime dönüştürür."""
    if not isinstance(value, str):
        return None
    mac = value.strip().replace("-", ":").upper()
    if not MAC_PATTERN.fullmatch(mac):
        return None
    if int(mac[:2], 16) & 1 or mac == "00:00:00:00:00:00":
        return None
    return mac


def evaluate_pxe_authorization(device, deployment, requested_mac):
    """Kayıtlı cihaz, açık yönetici dağıtımı ve cihaz kimliğini doğrular."""
    mac = normalize_mac(requested_mac)
    if mac is None:
        return PxeAuthorization(False, "invalid_mac")
    if device is None:
        return PxeAuthorization(False, "device_not_registered", mac_address=mac)
    if deployment is None:
        return PxeAuthorization(False, "deployment_not_found", mac_address=mac)

    device_mac = normalize_mac(getattr(device, "mac_address", None))
    deployment_mac = normalize_mac(getattr(deployment, "mac_address", None))
    if device_mac != mac or deployment_mac != mac:
        return PxeAuthorization(False, "mac_mismatch", mac_address=mac)
    if getattr(device, "id", None) != getattr(deployment, "device_id", None):
        return PxeAuthorization(False, "device_mismatch", mac_address=mac)

    state = getattr(deployment, "state", None)
    if state not in ACTIVE_PXE_STATES:
        return PxeAuthorization(False, "deployment_not_active", mac_address=mac)

    deployment_id = getattr(deployment, "deployment_id", None)
    image_id = getattr(deployment, "image_id", None)
    if not deployment_id or not image_id:
        return PxeAuthorization(False, "deployment_data_incomplete", mac_address=mac)

    # MAC tek başına yetki değildir; aktif yönetici dağıtımı da bulunmalıdır.
    if is_agentless_registered_device(device):
        return PxeAuthorization(
            True,
            "authorized_agentless_initial_imaging",
            mac_address=mac,
            deployment_id=deployment_id,
            image_id=image_id,
        )

    # UUID veya token'ın tek başına bulunması ajansız kayıt sayılmaz.
    if not getattr(device, "device_id", None) or not getattr(device, "agent_token_hash", None):
        return PxeAuthorization(False, "partial_agent_identity", mac_address=mac)

    operating_system = (getattr(device, "operating_system", "") or "").strip().casefold()
    if operating_system != "pardus":
        return PxeAuthorization(False, "unsupported_operating_system", mac_address=mac)
    if getattr(device, "last_seen", None) is None:
        return PxeAuthorization(False, "device_not_verified", mac_address=mac)
    if not is_verified_pardus_device(device):
        return PxeAuthorization(False, "device_not_online_or_verified", mac_address=mac)

    return PxeAuthorization(
        True,
        "authorized",
        mac_address=mac,
        deployment_id=deployment_id,
        image_id=image_id,
    )
