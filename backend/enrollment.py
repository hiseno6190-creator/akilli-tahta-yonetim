from datetime import datetime, timedelta
import base64
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from databases import get_db
from models import Device, EnrollmentChallenge
from security import (
    verify_admin_token,
    create_agent_token,
)
from enrollment_schemas import AgentEnrollmentRequest


router = APIRouter()
CHALLENGE_TTL_SECONDS = 120


@router.get("/agent/enroll/challenge")
def create_enrollment_challenge(db: Session = Depends(get_db)):
    """Tek kullanımlık ve kısa ömürlü kayıt meydan okuması üretir."""
    now = datetime.utcnow()
    db.query(EnrollmentChallenge).filter(
        EnrollmentChallenge.expires_at <= now
    ).delete(synchronize_session=False)
    challenge_id = secrets.token_urlsafe(32)
    db.add(EnrollmentChallenge(
        challenge_id=challenge_id,
        expires_at=now + timedelta(seconds=CHALLENGE_TTL_SECONDS),
        consumed=False,
    ))
    db.commit()
    return {"challenge_id": challenge_id, "expires_in": CHALLENGE_TTL_SECONDS}


def enrollment_signature_message(request):
    return (
        "akilli-tahta-agent-enroll-v1\\n"
        f"{request.challenge_id}\\n"
        f"{request.mac_address.upper()}\\n"
        f"{request.device_id}\\n"
        f"{request.agent_version}\\n"
        f"{request.public_key}"
    ).encode("utf-8")


@router.post("/agent/enroll")
def enroll_agent(
    request: AgentEnrollmentRequest,
    db: Session = Depends(get_db),
):
    """Cihaz özel anahtar sahipliğini doğrulayarak otomatik kayıt yapar."""
    now = datetime.utcnow()
    # Tek kullanımlılığı eşzamanlı isteklerde de garanti etmek için atomik tüket.
    consumed_count = (
        db.query(EnrollmentChallenge)
        .filter(
            EnrollmentChallenge.challenge_id == request.challenge_id,
            EnrollmentChallenge.consumed.is_(False),
            EnrollmentChallenge.expires_at > now,
        )
        .update(
            {EnrollmentChallenge.consumed: True},
            synchronize_session=False,
        )
    )
    db.commit()
    if consumed_count != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kayıt meydan okuması geçersiz, süresi dolmuş veya kullanılmış.",
        )
    try:
        Ed25519PublicKey.from_public_bytes(
            base64.b64decode(request.public_key, validate=True)
        ).verify(
            base64.b64decode(request.signature, validate=True),
            enrollment_signature_message(request),
        )
    except (ValueError, InvalidSignature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cihaz özel anahtarına sahip olduğunu kanıtlayamadı.",
        )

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
