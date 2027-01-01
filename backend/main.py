from datetime import datetime, timezone

from security import (
    verify_admin_token,
    create_agent_token,
    verify_agent_token,
)

from fastapi import FastAPI, Depends, HTTPException, status, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import inspect, text

import sys
import logging
import os

from pathlib import Path

from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import models

from network_scanner import get_local_networks, scan_local_network
from pxe_network import get_pxe_network_status
from databases import Base, engine, get_db
from models import Device, RevokedClientCertificate

from schemas import (
    DeviceCreate,
    DeviceUpdate,
    DeviceResponse,
    DeviceBackup,
    DeviceBackupItem,
    DeviceRestoreResult,
    AgentHeartbeat,
    NetworkScanRequest,
)


BUNDLE_DIR = Path(
    getattr(
        sys,
        "_MEIPASS",
        Path(__file__).resolve().parent.parent,
    )
)

FRONTEND_DIR = BUNDLE_DIR / "dist"


# Veritabanı tablolarını oluştur.
Base.metadata.create_all(bind=engine)


# Eski veritabanlarını güncelle.
device_columns = {
    column["name"]
    for column in inspect(engine).get_columns("devices")
}

simple_columns = {
    "agent_token_hash": "VARCHAR(64)",
    "floor": "VARCHAR(50)",
    "classroom": "VARCHAR(80)",
    "telemetry": "JSON",
    "device_id": "VARCHAR(36)",
    "enrollment_code_hash": "VARCHAR(64)",
    "enrollment_expires_at": "DATETIME",
    "public_key": "VARCHAR(44)",
    "client_cert_serial": "VARCHAR(40)",
    "client_cert_expires_at": "DATETIME",
    "client_cert_revoked_at": "DATETIME",
    "client_auth_blocked": "BOOLEAN NOT NULL DEFAULT 0",
}

with engine.begin() as connection:
    for column_name, column_type in simple_columns.items():
        if column_name not in device_columns:
            connection.execute(
                text(
                    f"ALTER TABLE devices "
                    f"ADD COLUMN {column_name} {column_type}"
                )
            )

    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS "
            "ix_devices_device_id ON devices (device_id)"
        )
    )

    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS "
            "ix_devices_public_key ON devices (public_key)"
        )
    )


from enrollment import router as enrollment_router


app = FastAPI(
    title="Akıllı Tahta Yönetim Sistemi API",
    description="Okuldaki yetkili akıllı tahtaların yönetim sunucusu.",
    version="0.5.0",
)

app.include_router(enrollment_router)


TLS_CONFIG_DIR = Path(os.getenv("APPDATA", str(Path.home())))
TLS_CONFIG_DIR = TLS_CONFIG_DIR / "AkilliTahtaYonetim"
CA_CERTIFICATE_PATH = TLS_CONFIG_DIR / "ca.crt"


LOG_DIR = Path(os.getenv("APPDATA", str(Path.home())))
LOG_DIR = LOG_DIR / "AkilliTahtaYonetim"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=str(LOG_DIR / "uygulama-hata.log"),
    level=logging.ERROR,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)


@app.exception_handler(Exception)
async def beklenmeyen_hata(request: Request, exc: Exception):
    logging.exception(
        "API HATASI: %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Sunucu hatası. Ayrıntılar hata kayıt dosyasına yazıldı."
        },
    )


@app.middleware("http")
async def require_mtls_for_agent_traffic(request: Request, call_next):
    path = request.url.path
    bootstrap_paths = {"/agent/enroll/challenge", "/agent/enroll"}
    is_agent_api = path.startswith("/agent/") or path.startswith("/imaging/agent/")
    listener = request.scope.get("server")
    listener_port = listener[1] if isinstance(listener, (tuple, list)) and len(listener) > 1 else None
    if is_agent_api and path not in bootstrap_paths:
        if listener_port != 8001:
            return JSONResponse(
                status_code=426,
                content={"detail": "Ajan API trafiği istemci sertifikası zorunlu mTLS bağlantı noktasını kullanmalıdır."},
            )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


@app.get("/")
def ana_sayfa():
    index_file = FRONTEND_DIR / "index.html"

    if index_file.exists():
        return FileResponse(index_file)

    return {
        "uygulama": "Akıllı Tahta Yönetim Sistemi",
        "durum": "çalışıyor",
        "surum": "0.2.0",
    }


@app.get("/health")
def saglik_kontrolu():
    return {
        "durum": "healthy",
        "sunucu": "aktif",
    }


@app.get(
    "/security/ca-certificate",
    dependencies=[Depends(verify_admin_token)],
)
def download_ca_certificate():
    if not CA_CERTIFICATE_PATH.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sunucunun CA sertifikası henüz oluşturulmadı.",
        )
    return FileResponse(
        path=str(CA_CERTIFICATE_PATH),
        media_type="application/x-pem-file",
        filename="ca.crt",
        headers={"Cache-Control": "no-store"},
    )


@app.get(
    "/network/interfaces",
    dependencies=[Depends(verify_admin_token)],
)
def aglari_listele():
    return {
        "networks": get_local_networks()
    }


@app.get(
    "/pxe/network/status",
    dependencies=[Depends(verify_admin_token)],
)
def pxe_ag_durumu():
    """PXE için seçilmiş ağ arayüzünü denetler; servis başlatmaz."""
    return get_pxe_network_status()


@app.post(
    "/network/scan",
    dependencies=[Depends(verify_admin_token)],
)
def agi_tara(request: NetworkScanRequest):
    try:
        return scan_local_network(request.network)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )


@app.get(
    "/devices",
    response_model=list[DeviceResponse],
    dependencies=[Depends(verify_admin_token)],
)
def cihazlari_listele(db: Session = Depends(get_db)):
    devices = db.query(Device).order_by(Device.id).all()
    now = datetime.now(timezone.utc)

    for device in devices:
        seen = device.last_seen

        if seen is not None and seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)

        device.status = (
            "online"
            if seen and (now - seen).total_seconds() <= 180
            else "offline"
        )

    return devices


@app.post(
    "/devices",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_admin_token)],
)
def cihaz_kaydet(
    device: DeviceCreate,
    db: Session = Depends(get_db),
):
    mevcut_cihaz = (
        db.query(Device)
        .filter(Device.mac_address == device.mac_address)
        .first()
    )

    if mevcut_cihaz:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu MAC adresiyle kayıtlı bir cihaz zaten var.",
        )

    yeni_cihaz = Device(
        mac_address=device.mac_address,
        board_name=device.board_name,
        floor=device.floor,
        classroom=device.classroom,
        ip_address=device.ip_address,
        operating_system=device.operating_system,
        agent_version=device.agent_version,
        status="offline",
    )

    db.add(yeni_cihaz)
    db.commit()
    db.refresh(yeni_cihaz)

    return yeni_cihaz


@app.put(
    "/devices/{device_id}",
    response_model=DeviceResponse,
    dependencies=[Depends(verify_admin_token)],
)
def cihaz_guncelle(
    device_id: int,
    device_update: DeviceUpdate,
    db: Session = Depends(get_db),
):
    mevcut_cihaz = (
        db.query(Device)
        .filter(Device.id == device_id)
        .first()
    )

    if mevcut_cihaz is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cihaz bulunamadı.",
        )

    guncel_veriler = device_update.model_dump(exclude_unset=True)

    if not guncel_veriler:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Güncellenecek en az bir alan gönderilmelidir.",
        )

    if (
        "board_name" in guncel_veriler
        and guncel_veriler["board_name"] is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Tahta adı boş bırakılamaz.",
        )

    for alan, deger in guncel_veriler.items():
        setattr(mevcut_cihaz, alan, deger)

    db.commit()
    db.refresh(mevcut_cihaz)

    return mevcut_cihaz


@app.post(
    "/devices/{device_id}/agent-token",
    dependencies=[Depends(verify_admin_token)],
)
def ajan_anahtari_olustur(
    device_id: int,
    db: Session = Depends(get_db),
):
    cihaz = (
        db.query(Device)
        .filter(Device.id == device_id)
        .first()
    )

    if cihaz is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cihaz bulunamadı.",
        )

    if cihaz.client_auth_blocked or cihaz.client_cert_revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sertifikası iptal edilmiş tahta için manuel token verilemez. Yönetici yeniden kayda izin vermeli ve tahta otomatik mTLS kaydını tamamlamalıdır.",
        )

    token, token_hash = create_agent_token()
    cihaz.agent_token_hash = token_hash

    db.commit()

    return {
        "device_id": cihaz.id,
        "board_name": cihaz.board_name,
        "agent_token": token,
        "message": "Ajan anahtarı oluşturuldu.",
    }


@app.post(
    "/devices/{device_id}/revoke-client-certificate",
    dependencies=[Depends(verify_admin_token)],
)
def revoke_device_client_certificate(device_id: int, db: Session = Depends(get_db)):
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Tahta bulunamadı.")
    now = datetime.utcnow()
    if device.client_cert_serial and not device.client_cert_revoked_at:
        db.add(RevokedClientCertificate(
            serial=device.client_cert_serial,
            device_id=device.device_id or str(device.id),
            revoked_at=now,
        ))
        device.client_cert_revoked_at = now
    device.client_auth_blocked = True
    device.agent_token_hash = None
    db.commit()
    from mtls_server import write_certificate_revocation_list
    revoked = db.query(RevokedClientCertificate.serial, RevokedClientCertificate.revoked_at).all()
    write_certificate_revocation_list(TLS_CONFIG_DIR, revoked)
    return {"revoked": True, "device_id": device.device_id, "message": "Tahta sertifikası ve ajan erişim anahtarı iptal edildi."}


@app.post(
    "/devices/{device_id}/allow-client-certificate",
    dependencies=[Depends(verify_admin_token)],
)
def allow_device_client_certificate(device_id: int, db: Session = Depends(get_db)):
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Tahta bulunamadı.")
    device.client_auth_blocked = False
    db.commit()
    return {"allowed": True, "device_id": device.device_id, "message": "Tahta yeniden otomatik kayıt sertifikası alabilecek."}


@app.post("/agent/heartbeat")
def ajan_baglanti_bildirimi(
    heartbeat: AgentHeartbeat,
    x_agent_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not x_agent_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ajan anahtarı gerekli.",
        )

    cihaz = (
        db.query(Device)
        .filter(Device.mac_address == heartbeat.mac_address)
        .first()
    )

    if cihaz is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bu MAC adresiyle kayıtlı tahta bulunamadı.",
        )

    if not cihaz.agent_token_hash:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu tahta için ajan anahtarı oluşturulmamış.",
        )

    if not verify_agent_token(
        x_agent_token,
        cihaz.agent_token_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Geçersiz ajan anahtarı.",
        )

    gelen_device_id = str(heartbeat.device_id)

    if cihaz.device_id and cihaz.device_id != gelen_device_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cihaz UUID kimliği kayıtlı kimlikle eşleşmiyor.",
        )

    baska_cihaz = (
        db.query(Device)
        .filter(
            Device.device_id == gelen_device_id,
            Device.id != cihaz.id,
        )
        .first()
    )

    if baska_cihaz:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu UUID başka bir tahtaya kayıtlı.",
        )

    cihaz.device_id = gelen_device_id
    cihaz.ip_address = heartbeat.ip_address
    cihaz.operating_system = heartbeat.operating_system
    cihaz.agent_version = heartbeat.agent_version

    if heartbeat.telemetry is not None:
        cihaz.telemetry = heartbeat.telemetry.model_dump()

    cihaz.status = "online"
    cihaz.last_seen = datetime.now(timezone.utc)

    db.commit()

    return {
        "durum": "connected",
        "tahta": cihaz.board_name,
        "device_id": gelen_device_id,
        "mesaj": "Tahta bağlantısı ve cihaz kimliği doğrulandı.",
    }


@app.get(
    "/devices/backup",
    response_model=DeviceBackup,
    dependencies=[Depends(verify_admin_token)],
)
def cihaz_yedegi_olustur(db: Session = Depends(get_db)):
    cihazlar = db.query(Device).order_by(Device.mac_address).all()

    yedek_cihazlar = [
        DeviceBackupItem(
            mac_address=cihaz.mac_address,
            board_name=cihaz.board_name,
        )
        for cihaz in cihazlar
    ]

    return DeviceBackup(
        backup_version=1,
        created_at=datetime.now(timezone.utc),
        devices=yedek_cihazlar,
    )


@app.post(
    "/devices/restore",
    response_model=DeviceRestoreResult,
    dependencies=[Depends(verify_admin_token)],
)
def cihaz_yedegini_yukle(
    backup: DeviceBackup,
    db: Session = Depends(get_db),
):
    if backup.backup_version != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Desteklenmeyen yedek dosyası sürümü.",
        )

    mac_adresleri = [
        item.mac_address for item in backup.devices
    ]

    if len(mac_adresleri) != len(set(mac_adresleri)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Yedek dosyasında tekrar eden MAC adresleri var.",
        )

    guncellenen = 0
    bulunamayan = 0

    for item in backup.devices:
        cihaz = (
            db.query(Device)
            .filter(Device.mac_address == item.mac_address)
            .first()
        )

        if cihaz is None:
            bulunamayan += 1
            continue

        cihaz.board_name = item.board_name
        guncellenen += 1

    db.commit()

    return DeviceRestoreResult(
        updated=guncellenen,
        not_found=bulunamayan,
        message="Yedek geri yükleme işlemi tamamlandı.",
    )


from operations import router as operations_router
from imaging import router as imaging_router
from pxe_api import router as pxe_router
from atimage_boot import router as atimage_boot_router

app.include_router(operations_router)
app.include_router(imaging_router)
app.include_router(pxe_router)
app.include_router(atimage_boot_router)


if FRONTEND_DIR.exists():
    app.mount(
        "/",
        StaticFiles(directory=FRONTEND_DIR, html=True),
        name="frontend",
    )
