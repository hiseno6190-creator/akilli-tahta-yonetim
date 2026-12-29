
"""Windows ProxyDHCP hizmeti için güvenli PXE yetkilendirme API'si."""

import os
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from databases import get_db
from models import Device
from device_policy import is_verified_pardus_device
from pxe_policy import evaluate_pxe_authorization, normalize_mac


router = APIRouter(tags=["PXE"])


class PxeAuthorizationRequest(BaseModel):
    mac_address: str = Field(min_length=12, max_length=17)


def verify_pxe_service(
    x_pxe_service_token: str | None = Header(
        default=None,
        alias="X-PXE-Service-Token",
    ),
):
    expected_token = os.getenv("PXE_SERVICE_TOKEN")

    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="PXE hizmet anahtarı sunucuda tanımlanmamış.",
        )

    if (
        not x_pxe_service_token
        or not secrets.compare_digest(
            x_pxe_service_token,
            expected_token,
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="PXE hizmet kimlik doğrulaması başarısız.",
        )

    return True


@router.post(
    "/pxe/authorize",
    dependencies=[Depends(verify_pxe_service)],
)
def authorize_pxe(
    request: PxeAuthorizationRequest,
    db: Session = Depends(get_db),
):
    mac = normalize_mac(request.mac_address)

    if mac is None:
        return {
            "authorized": False,
            "reason": "invalid_mac",
        }

    device = (
        db.query(Device)
        .filter(Device.mac_address == mac)
        .first()
    )

    if device is None:
        return {
            "authorized": False,
            "reason": "device_not_registered",
        }

    if not is_verified_pardus_device(device):
        return {
            "authorized": False,
            "reason": "device_not_online_or_verified",
        }

    # PXE için yalnızca henüz başlamamış veya açılış
    # aşamasındaki açık yönetici yetkileri geçerlidir.
    from imaging import (
        ImageDeployment,
        ISOImage,
        ISO_DIR,
    )

    deployments = (
        db.query(ImageDeployment)
        .filter(
            ImageDeployment.device_id == device.id,
            ImageDeployment.state.in_(("authorized", "booting")),
        )
        .order_by(ImageDeployment.id.desc())
        .limit(2)
        .all()
    )

    # Birden fazla aktif kayıt varsa hangisinin kullanılacağı
    # belirsizdir. Güvenli tarafta kalıp erişimi reddet.
    if len(deployments) != 1:
        return {
            "authorized": False,
            "reason": (
                "deployment_not_found"
                if not deployments
                else "multiple_active_deployments"
            ),
        }

    deployment = deployments[0]

    decision = evaluate_pxe_authorization(
        device,
        deployment,
        mac,
    )

    if not decision.allowed:
        return {
            "authorized": False,
            "reason": decision.reason,
        }

    iso = (
        db.query(ISOImage)
        .filter(ISOImage.image_id == deployment.image_id)
        .first()
    )

    if iso is None:
        return {
            "authorized": False,
            "reason": "image_not_found",
        }

    iso_root = Path(ISO_DIR).resolve()
    iso_path = (iso_root / iso.stored_filename).resolve()

    # Depo dışına çıkan dosya yollarını ve sembolik bağlantıları
    # kabul etme.
    if (
        iso_path.parent != iso_root
        or not iso_path.is_file()
    ):
        return {
            "authorized": False,
            "reason": "image_file_missing",
        }

    if iso_path.stat().st_size != iso.size_bytes:
        return {
            "authorized": False,
            "reason": "image_size_mismatch",
        }

    return {
        "authorized": True,
        "deployment_id": deployment.deployment_id,
        "image_id": iso.image_id,
        "filename": iso.filename,
        "stored_filename": iso.stored_filename,
        "size_bytes": iso.size_bytes,
        "sha256": iso.sha256,
    }
