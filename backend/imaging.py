
"""ISO deposu, yönetici kontrollü imajlama yetkisi ve işlem takibi."""

import hashlib
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Integer, String, inspect, text
from sqlalchemy.orm import Session

from databases import Base, DATA_DIR, engine, get_db
from models import Device
from security import verify_admin_token, verify_agent_token


router = APIRouter(prefix="/imaging", tags=["Imaging"])

ISO_DIR = DATA_DIR / "imaging" / "isos"
ISO_DIR.mkdir(parents=True, exist_ok=True)

MAX_ISO_SIZE = 20 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024

ACTIVE_STATES = {"authorized", "booting", "imaging", "verifying"}
TERMINAL_STATES = {"completed", "failed", "cancelled"}

ALLOWED_TRANSITIONS = {
    "authorized": {"booting", "imaging", "failed"},
    "booting": {"imaging", "failed"},
    "imaging": {"verifying", "failed"},
    "verifying": {"completed", "failed"},
}


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ISOImage(Base):
    __tablename__ = "imaging_isos"

    id = Column(Integer, primary_key=True, index=True)
    image_id = Column(String(36), unique=True, nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    stored_filename = Column(String(80), unique=True, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False)


class ImageDeployment(Base):
    __tablename__ = "imaging_deployments"

    id = Column(Integer, primary_key=True, index=True)
    deployment_id = Column(String(36), unique=True, nullable=False, index=True)
    image_id = Column(String(36), nullable=False, index=True)
    device_id = Column(Integer, nullable=False, index=True)
    mac_address = Column(String(17), nullable=False)
    board_name = Column(String(100), nullable=False)
    image_filename = Column(String(255), nullable=False)

    state = Column(String(20), nullable=False, default="authorized")
    progress_percent = Column(Integer, nullable=False, default=0)
    bytes_written = Column(Integer, nullable=False, default=0)
    total_bytes = Column(Integer, nullable=False, default=0)

    error_message = Column(String(500), nullable=True)

    created_at = Column(DateTime, nullable=False)
    authorized_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False)


Base.metadata.create_all(bind=engine)


def migrate_deployment_columns():
    inspector = inspect(engine)

    if "imaging_deployments" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("imaging_deployments")
    }

    additions = {
        "progress_percent": "INTEGER NOT NULL DEFAULT 0",
        "bytes_written": "INTEGER NOT NULL DEFAULT 0",
        "total_bytes": "INTEGER NOT NULL DEFAULT 0",
        "error_message": "VARCHAR(500)",
        "started_at": "DATETIME",
        "completed_at": "DATETIME",
        "updated_at": "DATETIME",
    }

    with engine.begin() as connection:
        for name, sql_type in additions.items():
            if name not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE imaging_deployments "
                        f"ADD COLUMN {name} {sql_type}"
                    )
                )


migrate_deployment_columns()


class DeploymentRequest(BaseModel):
    image_id: str = Field(min_length=36, max_length=36)
    devices: list[int] = Field(min_length=1, max_length=200)


class DeploymentStatusRequest(BaseModel):
    state: Literal["booting", "imaging", "verifying", "completed", "failed"]
    progress_percent: int = Field(default=0, ge=0, le=100)
    bytes_written: int = Field(default=0, ge=0)
    total_bytes: int = Field(default=0, ge=0)
    message: str | None = Field(default=None, max_length=500)


def image_to_dict(image):
    created_at = image.created_at

    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    return {
        "id": image.image_id,
        "filename": image.filename,
        "size_bytes": image.size_bytes,
        "size_gib": round(image.size_bytes / (1024 ** 3), 2),
        "sha256": image.sha256,
        "created_at": created_at.isoformat(),
    }


def deployment_to_dict(item):
    return {
        "id": item.deployment_id,
        "image_id": item.image_id,
        "image_filename": item.image_filename,
        "device_id": item.device_id,
        "mac_address": item.mac_address,
        "board_name": item.board_name,
        "state": item.state,
        "progress_percent": item.progress_percent,
        "bytes_written": item.bytes_written,
        "total_bytes": item.total_bytes,
        "error_message": item.error_message,
        "created_at": item.created_at.replace(
            tzinfo=timezone.utc
        ).isoformat(),
        "authorized_at": item.authorized_at.replace(
            tzinfo=timezone.utc
        ).isoformat(),
        "started_at": (
            item.started_at.replace(tzinfo=timezone.utc).isoformat()
            if item.started_at else None
        ),
        "completed_at": (
            item.completed_at.replace(tzinfo=timezone.utc).isoformat()
            if item.completed_at else None
        ),
        "updated_at": item.updated_at.replace(
            tzinfo=timezone.utc
        ).isoformat(),
    }


# ------------------------------------------------------------
# ISO DOSYALARI
# ------------------------------------------------------------

@router.get(
    "/isos",
    dependencies=[Depends(verify_admin_token)],
)
def list_isos(db: Session = Depends(get_db)):
    images = (
        db.query(ISOImage)
        .order_by(ISOImage.created_at.desc())
        .all()
    )
    return [image_to_dict(image) for image in images]


@router.post(
    "/isos",
    dependencies=[Depends(verify_admin_token)],
)
async def upload_iso(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    original_name = Path(file.filename or "").name.strip()

    if not original_name or not original_name.lower().endswith(".iso"):
        raise HTTPException(400, "Yalnızca .iso uzantılı dosyalar yüklenebilir.")

    original_name = re.sub(
        r"[^A-Za-z0-9._() -]",
        "_",
        original_name,
    )[:255]

    image_id = str(uuid.uuid4())
    stored_filename = f"{image_id}.iso"
    temporary_path = ISO_DIR / f"{image_id}.uploading"
    final_path = ISO_DIR / stored_filename

    digest = hashlib.sha256()
    total_size = 0

    try:
        with temporary_path.open("xb") as destination:
            while True:
                chunk = await file.read(CHUNK_SIZE)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_ISO_SIZE:
                    raise HTTPException(
                        413,
                        "ISO dosyası izin verilen 20 GiB sınırını aşıyor.",
                    )

                digest.update(chunk)
                destination.write(chunk)

            destination.flush()
            os.fsync(destination.fileno())

        if total_size == 0:
            raise HTTPException(400, "Boş ISO dosyası yüklenemez.")

        os.replace(temporary_path, final_path)

        image = ISOImage(
            image_id=image_id,
            filename=original_name,
            stored_filename=stored_filename,
            size_bytes=total_size,
            sha256=digest.hexdigest(),
            created_at=utc_now(),
        )

        db.add(image)
        db.commit()
        db.refresh(image)

        return {
            "message": "ISO dosyası güvenli biçimde kaydedildi.",
            "image": image_to_dict(image),
        }

    except HTTPException:
        temporary_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        raise

    except OSError as error:
        temporary_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        raise HTTPException(
            507,
            f"ISO dosyası diske kaydedilemedi: {error}",
        )

    except Exception:
        temporary_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        db.rollback()
        raise

    finally:
        await file.close()


@router.get(
    "/isos/{image_id}/file",
    dependencies=[Depends(verify_admin_token)],
)
def download_iso(
    image_id: str,
    db: Session = Depends(get_db),
):
    image = db.query(ISOImage).filter_by(image_id=image_id).first()

    if image is None:
        raise HTTPException(404, "ISO kaydı bulunamadı.")

    path = ISO_DIR / image.stored_filename

    if not path.is_file():
        raise HTTPException(410, "ISO dosyası sunucuda bulunamadı.")

    return FileResponse(
        path=path,
        media_type="application/octet-stream",
        filename=image.filename,
    )


@router.delete(
    "/isos/{image_id}",
    dependencies=[Depends(verify_admin_token)],
)
def delete_iso(
    image_id: str,
    db: Session = Depends(get_db),
):
    image = db.query(ISOImage).filter_by(image_id=image_id).first()

    if image is None:
        raise HTTPException(404, "ISO kaydı bulunamadı.")

    active = (
        db.query(ImageDeployment)
        .filter(
            ImageDeployment.image_id == image_id,
            ImageDeployment.state.in_(ACTIVE_STATES),
        )
        .first()
    )

    if active:
        raise HTTPException(
            409,
            "Bu ISO devam eden bir imajlama işleminde kullanılıyor.",
        )

    path = ISO_DIR / image.stored_filename

    if path.exists():
        try:
            path.unlink()
        except OSError as error:
            raise HTTPException(
                500,
                f"ISO dosyası silinemedi: {error}",
            )

    db.delete(image)
    db.commit()

    return {"message": "ISO dosyası silindi."}


# ------------------------------------------------------------
# İMAJLAMA YETKİLENDİRME VE TAKİP
# ------------------------------------------------------------

@router.get(
    "/deployments",
    dependencies=[Depends(verify_admin_token)],
)
def list_deployments(db: Session = Depends(get_db)):
    items = (
        db.query(ImageDeployment)
        .order_by(ImageDeployment.id.desc())
        .limit(500)
        .all()
    )
    return [deployment_to_dict(item) for item in items]


@router.post(
    "/deployments",
    dependencies=[Depends(verify_admin_token)],
)
def create_deployments(
    request: DeploymentRequest,
    db: Session = Depends(get_db),
):
    image = (
        db.query(ISOImage)
        .filter_by(image_id=request.image_id)
        .first()
    )

    if image is None:
        raise HTTPException(404, "Seçilen ISO bulunamadı.")

    image_path = ISO_DIR / image.stored_filename

    if not image_path.is_file():
        raise HTTPException(410, "Seçilen ISO dosyası sunucuda bulunamadı.")

    device_ids = sorted(set(request.devices))

    devices = (
        db.query(Device)
        .filter(Device.id.in_(device_ids))
        .all()
    )

    if len(devices) != len(device_ids):
        raise HTTPException(404, "Seçilen tahtalardan biri bulunamadı.")

    invalid_devices = []

    for device in devices:
        operating_system = (
            device.operating_system or ""
        ).strip().casefold()

        if (
            not device.agent_token_hash
            or not device.device_id
            or operating_system != "pardus"
            or not device.last_seen
        ):
            invalid_devices.append(
                f"{device.board_name} ({device.mac_address})"
            )

    if invalid_devices:
        raise HTTPException(
            403,
            "İmajlama için ajan kimliği ve Pardus doğrulaması "
            "gereklidir: " + ", ".join(invalid_devices),
        )

    active_devices = (
        db.query(ImageDeployment.device_id)
        .filter(
            ImageDeployment.device_id.in_(device_ids),
            ImageDeployment.state.in_(ACTIVE_STATES),
        )
        .all()
    )

    busy_ids = {row[0] for row in active_devices}

    if busy_ids:
        busy_names = [
            f"{device.board_name} ({device.mac_address})"
            for device in devices
            if device.id in busy_ids
        ]
        raise HTTPException(
            409,
            "Devam eden imajlama işlemi bulunan tahtalar var: "
            + ", ".join(busy_names),
        )

    now = utc_now()
    created = []

    for device in devices:
        item = ImageDeployment(
            deployment_id=str(uuid.uuid4()),
            image_id=image.image_id,
            device_id=device.id,
            mac_address=device.mac_address,
            board_name=device.board_name,
            image_filename=image.filename,
            state="authorized",
            progress_percent=0,
            bytes_written=0,
            total_bytes=image.size_bytes,
            created_at=now,
            authorized_at=now,
            updated_at=now,
        )
        db.add(item)
        created.append(item)

    db.commit()

    for item in created:
        db.refresh(item)

    return {
        "message": "İmajlama yetkisi oluşturuldu.",
        "count": len(created),
        "deployments": [
            deployment_to_dict(item) for item in created
        ],
    }


@router.post(
    "/deployments/{deployment_id}/cancel",
    dependencies=[Depends(verify_admin_token)],
)
def cancel_deployment(
    deployment_id: str,
    db: Session = Depends(get_db),
):
    item = (
        db.query(ImageDeployment)
        .filter_by(deployment_id=deployment_id)
        .first()
    )

    if item is None:
        raise HTTPException(404, "İmajlama işlemi bulunamadı.")

    if item.state != "authorized":
        raise HTTPException(
            409,
            "PXE işlemi başlamış veya tamamlanmış. "
            "Bu aşamada panelden iptal edilemez.",
        )

    item.state = "cancelled"
    item.completed_at = utc_now()
    item.updated_at = item.completed_at

    db.commit()

    return {
        "message": "İmajlama yetkisi iptal edildi.",
        "deployment": deployment_to_dict(item),
    }


# ------------------------------------------------------------
# TAHTA / AJAN DURUM BİLDİRİMİ
# ------------------------------------------------------------

@router.post("/agent/{device_uuid}/deployments/{deployment_id}/status")
def report_deployment_status(
    device_uuid: str,
    deployment_id: str,
    request: DeploymentStatusRequest,
    x_agent_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = (
        db.query(Device)
        .filter_by(device_id=device_uuid)
        .first()
    )

    if (
        device is None
        or not x_agent_token
        or not device.agent_token_hash
        or not verify_agent_token(
            x_agent_token,
            device.agent_token_hash,
        )
    ):
        raise HTTPException(
            401,
            "Geçersiz cihaz kimliği veya ajan anahtarı.",
        )

    item = (
        db.query(ImageDeployment)
        .filter_by(deployment_id=deployment_id)
        .first()
    )

    if item is None or item.device_id != device.id:
        raise HTTPException(
            404,
            "Bu tahta için yetkilendirilmiş imajlama işlemi bulunamadı.",
        )

    if item.state in TERMINAL_STATES:
        raise HTTPException(
            409,
            "İmajlama işlemi daha önce sonuçlandırılmış.",
        )

    allowed = ALLOWED_TRANSITIONS.get(item.state, set())

    if request.state not in allowed:
        raise HTTPException(
            409,
            f"Geçersiz işlem geçişi: {item.state} -> {request.state}",
        )

    if request.bytes_written > request.total_bytes and request.total_bytes:
        raise HTTPException(
            400,
            "Yazılan veri miktarı toplam veri miktarını aşamaz.",
        )

    if request.state == "completed" and request.progress_percent != 100:
        raise HTTPException(
            400,
            "Tamamlanan işlem yüzde 100 ilerleme bildirmelidir.",
        )

    if request.progress_percent < item.progress_percent:
        raise HTTPException(
            400,
            "İlerleme yüzdesi geriye alınamaz.",
        )

    now = utc_now()

    if item.started_at is None:
        item.started_at = now

    item.state = request.state
    item.progress_percent = request.progress_percent
    item.bytes_written = request.bytes_written
    item.total_bytes = request.total_bytes or item.total_bytes
    item.error_message = (
        request.message.strip()[:500]
        if request.state == "failed" and request.message
        else None
    )
    item.updated_at = now

    if request.state in TERMINAL_STATES:
        item.completed_at = now

    db.commit()

    return {
        "ok": True,
        "deployment": deployment_to_dict(item),
    }
