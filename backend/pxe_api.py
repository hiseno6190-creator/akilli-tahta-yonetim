"""Windows ProxyDHCP hizmeti için güvenli PXE API'si."""

import os
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from databases import get_db
from models import Device
from pxe_policy import evaluate_pxe_authorization, normalize_mac
from pxe_boot_tickets import (
    BOOT_TICKET_TTL_SECONDS,
    consume_boot_ticket,
    issue_boot_ticket,
)


router = APIRouter(tags=["PXE"])


class PxeAuthorizationRequest(BaseModel):
    mac_address: str = Field(min_length=12, max_length=17)


class PxeRedeemRequest(BaseModel):
    mac_address: str = Field(min_length=12, max_length=17)
    boot_ticket: str = Field(min_length=20, max_length=128)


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


def get_authorized_resources(db, mac):
    if mac is None:
        return None, None, None, "invalid_mac"

    device = (
        db.query(Device)
        .filter(Device.mac_address == mac)
        .first()
    )

    if device is None:
        return None, None, None, "device_not_registered"

    from imaging import ImageDeployment, ISOImage, ISO_DIR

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

    if len(deployments) != 1:
        reason = (
            "deployment_not_found"
            if not deployments
            else "multiple_active_deployments"
        )
        return None, None, None, reason

    deployment = deployments[0]

    decision = evaluate_pxe_authorization(
        device,
        deployment,
        mac,
    )

    if not decision.allowed:
        return None, None, None, decision.reason

    iso = (
        db.query(ISOImage)
        .filter(ISOImage.image_id == deployment.image_id)
        .first()
    )

    if iso is None:
        return None, None, None, "image_not_found"

    iso_root = Path(ISO_DIR).resolve()
    iso_path = (iso_root / iso.stored_filename).resolve()

    if iso_path.parent != iso_root or not iso_path.is_file():
        return None, None, None, "image_file_missing"

    if iso_path.stat().st_size != iso.size_bytes:
        return None, None, None, "image_size_mismatch"

    return device, deployment, iso, None


@router.post(
    "/pxe/authorize",
    dependencies=[Depends(verify_pxe_service)],
)
def authorize_pxe(
    request: PxeAuthorizationRequest,
    db: Session = Depends(get_db),
):
    mac = normalize_mac(request.mac_address)

    device, deployment, iso, reason = get_authorized_resources(
        db,
        mac,
    )

    if reason:
        return {
            "authorized": False,
            "reason": reason,
        }

    token, expires_at = issue_boot_ticket(
        db,
        device,
        mac,
        deployment,
        iso,
    )

    return {
        "authorized": True,
        "boot_ticket": token,
        "expires_at": expires_at.isoformat() + "Z",
        "expires_in_seconds": BOOT_TICKET_TTL_SECONDS,
        "deployment_id": deployment.deployment_id,
    }


@router.post(
    "/pxe/redeem",
    dependencies=[Depends(verify_pxe_service)],
)
def redeem_pxe_ticket(
    request: PxeRedeemRequest,
    db: Session = Depends(get_db),
):
    mac = normalize_mac(request.mac_address)

    if mac is None:
        return {
            "authorized": False,
            "reason": "invalid_mac",
        }

    ticket = consume_boot_ticket(
        db,
        request.boot_ticket,
        mac,
    )

    if ticket is None:
        return {
            "authorized": False,
            "reason": "invalid_expired_or_used_ticket",
        }

    device, deployment, iso, reason = get_authorized_resources(
        db,
        mac,
    )

    if reason:
        return {
            "authorized": False,
            "reason": reason,
        }

    if (
        device.id != ticket.device_id
        or deployment.deployment_id != ticket.deployment_id
        or iso.image_id != ticket.image_id
    ):
        return {
            "authorized": False,
            "reason": "ticket_binding_mismatch",
        }

    # Açılış başarıyla yetkilendirildi; dağıtımı booting'e taşı.
    if deployment.state == "authorized":
        from imaging import utc_now

        now = utc_now()
        deployment.state = "booting"
        deployment.started_at = now
        deployment.updated_at = now
        db.commit()
        db.refresh(deployment)

    return {
        "authorized": True,
        "deployment_id": deployment.deployment_id,
        "image_id": iso.image_id,
        "filename": iso.filename,
        "stored_filename": iso.stored_filename,
        "size_bytes": iso.size_bytes,
        "sha256": iso.sha256,
    }


@router.get(
    "/pxe/image/{deployment_id}",
    dependencies=[Depends(verify_pxe_service)],
)
def download_authorized_pxe_image(
    deployment_id: str,
    mac_address: str = Query(..., min_length=12, max_length=17),
    db: Session = Depends(get_db),
):
    """PXE servisinin yetkili tahtaya ait ISO'yu HTTP ile almasını sağlar.

    Bu uç nokta PXE servis anahtarı ister; MAC, aktif dağıtım ve ISO
    dosyası yeniden doğrulanır. Yönetici indirme uç noktasından ayrıdır.
    """
    mac = normalize_mac(mac_address)
    if mac is None:
        raise HTTPException(status_code=400, detail="Geçersiz MAC adresi.")

    device, deployment, iso, reason = get_authorized_resources(db, mac)
    if reason:
        raise HTTPException(
            status_code=403,
            detail=f"PXE imaj aktarımı yetkilendirilmedi: {reason}",
        )

    if deployment.deployment_id != deployment_id:
        raise HTTPException(
            status_code=403,
            detail="Dağıtım kimliği bu MAC adresiyle eşleşmiyor.",
        )

    from imaging import ISO_DIR

    iso_root = Path(ISO_DIR).resolve()
    iso_path = (iso_root / iso.stored_filename).resolve()
    if iso_path.parent != iso_root or not iso_path.is_file():
        raise HTTPException(status_code=410, detail="ISO dosyası bulunamadı.")

    try:
        file_size = iso_path.stat().st_size
    except OSError:
        raise HTTPException(status_code=410, detail="ISO dosyası bulunamadı.")

    if file_size != iso.size_bytes:
        raise HTTPException(
            status_code=409,
            detail="ISO dosya boyutu kayıtlı değerle eşleşmiyor.",
        )

    return FileResponse(
        path=iso_path,
        media_type="application/octet-stream",
        filename=iso.filename,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "X-Image-SHA256": iso.sha256,
            "X-Image-Size": str(iso.size_bytes),
            "X-Deployment-ID": deployment.deployment_id,
        },
    )
