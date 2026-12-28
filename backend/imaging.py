"""Yönetici kontrollü ISO yükleme ve kalıcı depolama."""

import hashlib
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import Column, DateTime, Integer, String
from sqlalchemy.orm import Session

from databases import Base, DATA_DIR, engine, get_db
from security import verify_admin_token


router = APIRouter(prefix="/imaging", tags=["Imaging"])

ISO_DIR = DATA_DIR / "imaging" / "isos"
ISO_DIR.mkdir(parents=True, exist_ok=True)

MAX_ISO_SIZE = 20 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


class ISOImage(Base):
    __tablename__ = "imaging_isos"

    id = Column(Integer, primary_key=True, index=True)
    image_id = Column(String(36), unique=True, nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    stored_filename = Column(String(80), unique=True, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False)


Base.metadata.create_all(bind=engine)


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
        raise HTTPException(
            status_code=400,
            detail="Yalnızca .iso uzantılı dosyalar yüklenebilir.",
        )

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
                        status_code=413,
                        detail="ISO dosyası izin verilen 20 GiB sınırını aşıyor.",
                    )

                digest.update(chunk)
                destination.write(chunk)

            destination.flush()
            os.fsync(destination.fileno())

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Boş ISO dosyası yüklenemez.",
            )

        os.replace(temporary_path, final_path)

        image = ISOImage(
            image_id=image_id,
            filename=original_name,
            stored_filename=stored_filename,
            size_bytes=total_size,
            sha256=digest.hexdigest(),
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )

        db.add(image)
        db.commit()
        db.refresh(image)

        return {
            "message": "ISO dosyası güvenli biçimde kaydedildi.",
            "image": image_to_dict(image),
        }

    except HTTPException:
        if temporary_path.exists():
            temporary_path.unlink()
        if final_path.exists():
            final_path.unlink()
        raise

    except OSError as error:
        if temporary_path.exists():
            temporary_path.unlink()
        if final_path.exists():
            final_path.unlink()

        raise HTTPException(
            status_code=507,
            detail=f"ISO dosyası diske kaydedilemedi: {error}",
        )

    except Exception:
        if temporary_path.exists():
            temporary_path.unlink()
        if final_path.exists():
            final_path.unlink()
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
    image = (
        db.query(ISOImage)
        .filter(ISOImage.image_id == image_id)
        .first()
    )

    if image is None:
        raise HTTPException(404, "ISO kaydı bulunamadı.")

    path = ISO_DIR / image.stored_filename

    if not path.is_file():
        raise HTTPException(
            410,
            "ISO kaydı var ancak dosya sunucuda bulunamadı.",
        )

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
    image = (
        db.query(ISOImage)
        .filter(ISOImage.image_id == image_id)
        .first()
    )

    if image is None:
        raise HTTPException(404, "ISO kaydı bulunamadı.")

    path = ISO_DIR / image.stored_filename

    if path.exists():
        try:
            path.unlink()
        except OSError as error:
            raise HTTPException(
                status_code=500,
                detail=f"ISO dosyası silinemedi: {error}",
            )

    db.delete(image)
    db.commit()

    return {"message": "ISO dosyası silindi."}
