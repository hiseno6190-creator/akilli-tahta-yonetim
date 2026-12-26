from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import inspect, text

from databases import engine, get_db
from models import Device
from security import (
    verify_admin_token,
    create_agent_token,
    hash_agent_token,
)
from enrollment_schemas import (
    AgentEnrollmentRequest,
)

router = APIRouter()

# Eski veritabanlarına yeni alanları güvenli şekilde ekle.
columns = {
    column["name"]
    for column in inspect(engine).get_columns("devices")
}

with engine.begin() as connection:
    if "enrollment_code_hash" not in columns:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN enrollment_code_hash VARCHAR(64)"
            )
        )

    if "enrollment_expires_at" not in columns:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN enrollment_expires_at DATETIME"
            )
        )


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

    # Yüksek entropili, tek kullanımlık kayıt kodu.
    code = secrets.token_urlsafe(24)

    device.enrollment_code_hash = hash_agent_token(code)
    device.enrollment_expires_at = (
        datetime.now(timezone.utc) + timedelta(minutes=30)
    )

    # Yeni kayıt kodu oluşturulduğunda eski anahtarı iptal et.
    device.agent_token_hash = None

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
    device = (
        db.query(Device)
        .filter(Device.mac_address == request.mac_address)
        .first()
    )

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bu MAC adresi yönetim panelinde kayıtlı değil.",
        )

    if (
        not device.enrollment_code_hash
        or not device.enrollment_expires_at
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu tahta için geçerli kayıt kodu bulunmuyor.",
        )

    supplied_hash = hash_agent_token(request.enrollment_code)

    if not secrets.compare_digest(
        supplied_hash,
        device.enrollment_code_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kayıt kodu geçersiz.",
        )

    expires_at = device.enrollment_expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) >= expires_at:
        device.enrollment_code_hash = None
        device.enrollment_expires_at = None
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Kayıt kodunun süresi dolmuş. Panelden yeni kod üretin.",
        )

    incoming_device_id = str(request.device_id)

    other_device = (
        db.query(Device)
        .filter(
            Device.device_id == incoming_device_id,
            Device.id != device.id,
        )
        .first()
    )

    if other_device:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu cihaz kimliği başka bir tahtaya ait.",
        )

    token, token_hash = create_agent_token()

    device.device_id = incoming_device_id
    device.agent_token_hash = token_hash
    device.agent_version = request.agent_version
    device.enrollment_code_hash = None
    device.enrollment_expires_at = None
    device.status = "offline"

    db.commit()

    return {
        "device_id": incoming_device_id,
        "board_name": device.board_name,
        "agent_token": token,
        "message": "Tahta güvenli şekilde kaydedildi.",
    }
