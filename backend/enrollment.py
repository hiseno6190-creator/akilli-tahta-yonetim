"""Challenge-signed automatic enrollment and per-board mTLS certificates."""

from datetime import datetime, timedelta
import base64
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from databases import get_db
from models import Device, EnrollmentChallenge, RevokedClientCertificate
from security import create_agent_token
from enrollment_schemas import AgentEnrollmentRequest
from mtls_server import issue_device_certificate, write_certificate_revocation_list


router = APIRouter()
CHALLENGE_TTL_SECONDS = 120


def tls_config_directory():
    return Path(os.getenv("APPDATA", str(Path.home()))) / "AkilliTahtaYonetim"


@router.get("/agent/enroll/challenge")
def create_enrollment_challenge(db: Session = Depends(get_db)):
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
def enroll_agent(request: AgentEnrollmentRequest, db: Session = Depends(get_db)):
    now = datetime.utcnow()
    consumed_count = (
        db.query(EnrollmentChallenge)
        .filter(
            EnrollmentChallenge.challenge_id == request.challenge_id,
            EnrollmentChallenge.consumed.is_(False),
            EnrollmentChallenge.expires_at > now,
        )
        .update({EnrollmentChallenge.consumed: True}, synchronize_session=False)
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

    device = db.query(Device).filter(Device.mac_address == request.mac_address).first()
    incoming_device_id = str(request.device_id)

    if device is not None and device.client_auth_blocked:
        raise HTTPException(403, "Bu tahta için istemci sertifikası yönetici tarafından iptal edilmiş.")

    other_public_key = db.query(Device).filter(
        Device.public_key == request.public_key,
        Device.mac_address != request.mac_address,
    ).first()
    if other_public_key:
        raise HTTPException(409, "Bu açık anahtar başka bir tahtaya kayıtlı.")

    other_device = db.query(Device).filter(
        Device.device_id == incoming_device_id,
        Device.mac_address != request.mac_address,
    ).first()
    if other_device:
        raise HTTPException(409, "Bu cihaz kimliği başka bir tahtaya ait.")

    if device is None:
        suffix = request.mac_address.replace(":", "")[-6:]
        device = Device(
            mac_address=request.mac_address,
            board_name=f"Akıllı Tahta {suffix}",
            status="offline",
        )
        db.add(device)
        db.flush()

    if device.device_id and device.device_id != incoming_device_id:
        raise HTTPException(409, "Bu MAC adresi farklı cihaz kimliğiyle kaydedilmiş.")
    if device.public_key and device.public_key != request.public_key:
        raise HTTPException(409, "Bu tahtanın kayıtlı açık anahtarı değişmiş; otomatik değiştirme reddedildi.")

    tls_dir = tls_config_directory()
    certificate = issue_device_certificate(
        tls_dir, incoming_device_id, request.public_key
    )
    if device.client_cert_serial and not device.client_cert_revoked_at:
        db.add(RevokedClientCertificate(
            serial=device.client_cert_serial,
            device_id=incoming_device_id,
            revoked_at=now,
        ))

    token, token_hash = create_agent_token()
    device.device_id = incoming_device_id
    device.public_key = request.public_key
    device.client_cert_serial = certificate["serial"]
    device.client_cert_expires_at = datetime.fromisoformat(
        certificate["expires_at"]
    ).replace(tzinfo=None)
    device.client_cert_revoked_at = None
    device.agent_token_hash = token_hash
    device.agent_version = request.agent_version
    device.enrollment_code_hash = None
    device.enrollment_expires_at = None
    device.status = "offline"
    db.commit()
    db.refresh(device)

    revoked_rows = db.query(
        RevokedClientCertificate.serial,
        RevokedClientCertificate.revoked_at,
    ).all()
    write_certificate_revocation_list(tls_dir, revoked_rows)

    return {
        "device_id": incoming_device_id,
        "board_name": device.board_name,
        "agent_token": token,
        "client_certificate": certificate["certificate"],
        "client_certificate_serial": certificate["serial"],
        "client_certificate_expires_at": certificate["expires_at"],
        "message": "Tahta kaydedildi; cihaza özel CA imzalı mTLS sertifikası verildi.",
    }
