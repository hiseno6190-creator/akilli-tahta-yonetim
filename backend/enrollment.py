from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from databases import get_db
from models import Device
from security import (
    verify_admin_token,
    create_agent_token,
    hash_agent_token,
)
from enrollment_schemas import AgentEnrollmentRequest


router = APIRouter()


@router.post(
    "/devices/{device_id}/enrollment-code",
    dependencies=[Depends(verify_admin_token)],
)
def create_enrollment_code(
    device_id: int,
    db: Session = Depends(get_db),
):
    device = (
        db.query(Device)
        .filter(Device.id == device_id)
        .first()
    )

    if device is None:
        raise HTTPException(
            status_code=404,
            detail="Tahta bulunamadı.",
        )

    code = secrets.token_urlsafe(24)

    device.enrollment_code_hash = hash_agent_token(code)
    device.enrollment_expires_at = (
        datetime.now(timezone.utc) + timedelta(minutes=30)
    )

    db.commit()

    return {
        "device_id": device.id,
        "board_name": device.board_name,
        "enrollment_code": code,
        "expires_in_minutes": 30,
        "message": (
            "Kod 30 dakika geçerlidir ve yalnızca bir kez kullanılabilir."
        ),
    }


@router.post("/agent/enroll")
def enroll_agent(
    request: AgentEnrollmentRequest,
    db: Session = Depends(get_db),
):
    """İmajdan açılan tahtayı MAC + cihaz kimliği + açık anahtarla otomatik kaydeder."""
    device = (
        db.query(Device)
        .filter(Device.mac_address == request.mac_address)
        .first()
    )

    incoming_device_id = str(request.device_id)

    other_public_key = (
        db.query(Device)
        .filter(
            Device.public_key == request.public_key,
            Device.mac_address != request.mac_address,
        )
        .first()
    )
    if other_public_key:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu açık anahtar başka bir tahtaya kayıtlı.",
        )

    other_device = (
        db.query(Device)
        .filter(
            Device.device_id == incoming_device_id,
            Device.mac_address != request.mac_address,
        )
        .first()
    )
    if other_device:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu cihaz kimliği başka bir tahtaya ait.",
        )

    if device is None:
        suffix = request.mac_address.replace(":", "")[-6:]
        device = Device(
            mac_address=request.mac_address,
            board_name=f"Akıllı Tahta {suffix}",
            status="offline",
        )
        db.add(device)
        db.flush()

    # Kayıtlı bir fiziksel tahtanın kimliği veya anahtarı sessizce
    # başka bir kimlikle değiştirilemez. Aynı anahtarla tekrar kayıt
    # yapılması (ör. config kaybı) token yenilemesine izin verir.
    if device.device_id and device.device_id != incoming_device_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu MAC adresi daha önce farklı cihaz kimliğiyle kaydedilmiş.",
        )
    if device.public_key and device.public_key != request.public_key:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu tahtanın kayıtlı açık anahtarı değişmiş; otomatik değiştirme reddedildi.",
        )

    token, token_hash = create_agent_token()
    device.device_id = incoming_device_id
    device.public_key = request.public_key
    device.agent_token_hash = token_hash
    device.agent_version = request.agent_version
    device.enrollment_code_hash = None
    device.enrollment_expires_at = None
    device.status = "offline"

    db.commit()
    db.refresh(device)

    return {
        "device_id": incoming_device_id,
        "board_name": device.board_name,
        "agent_token": token,
        "message": "Tahta otomatik kaydedildi; ajan token'ı oluşturuldu.",
    }
