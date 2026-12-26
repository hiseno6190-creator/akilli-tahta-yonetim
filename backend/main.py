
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
from databases import Base, engine, get_db
from models import Device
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

# Derlenmiş web panelinin bulunduğu klasör
BUNDLE_DIR = Path(
    getattr(
        sys,
        "_MEIPASS",
        Path(__file__).resolve().parent.parent,
    )
)

FRONTEND_DIR = BUNDLE_DIR / "dist"

# Veritabanı tablolarını oluştur
Base.metadata.create_all(bind=engine)

# Mevcut veritabanını güvenli şekilde güncelle
device_columns = {
    column["name"]
    for column in inspect(engine).get_columns("devices")
}

if "agent_token_hash" not in device_columns:
    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN agent_token_hash VARCHAR(64)"
            )
        )

for column, length in (("floor", 50), ("classroom", 80)):
    if column not in device_columns:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE devices ADD COLUMN {column} VARCHAR({length})"))

if "telemetry" not in device_columns:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE devices ADD COLUMN telemetry JSON"))

# Yeni cihaz kimliği alanını mevcut veritabanına ekle.
if "device_id" not in device_columns:
    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN device_id VARCHAR(36)"
            )
        )

# Cihaz kimliklerinin birbirinden farklı olmasını sağla.
with engine.begin() as connection:
    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS "
            "ix_devices_device_id ON devices (device_id)"
        )
    )
    # Ajan kayıt alanlarını mevcut veritabanlarına ekle.
device_columns = {
    column["name"]
    for column in inspect(engine).get_columns("devices")
}

with engine.begin() as connection:
    if "enrollment_code_hash" not in device_columns:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN enrollment_code_hash VARCHAR(64)"
            )
        )

    if "enrollment_expires_at" not in device_columns:
        connection.execute(
            text(
                "ALTER TABLE devices "
                "ADD COLUMN enrollment_expires_at DATETIME"
            )
        )

# Veritabanı hazırlandıktan sonra kayıt yönlendiricisini yükle.
from enrollment import router as enrollment_router
app = FastAPI(
    title="Akıllı Tahta Yönetim Sistemi API",
    description="Okuldaki yetkili akıllı tahtaların yönetim sunucusu.",
    version="0.5.0",
)
app.include_router(enrollment_router)
# Windows hata kayıt sistemi
LOG_DIR = Path(os.getenv("APPDATA", str(Path.home())))
LOG_DIR = LOG_DIR / "AkilliTahtaYonetim"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=str(LOG_DIR / "uygulama-hata.log"),
    level=logging.ERROR,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)

# Beklenmeyen API hatalarını dosyaya kaydet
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

# Geliştirme aşamasında yerel arayüz bağlantısına izin ver.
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

# Yerel ağları listele
@app.get(
    "/network/interfaces",
    dependencies=[Depends(verify_admin_token)],
)
def aglari_listele():
    return {
        "networks": get_local_networks()
    }


# Seçilen yerel ağı tara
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
# Kayıtlı tüm tahtaları listele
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
        device.status = "online" if seen and (now - seen).total_seconds() <= 180 else "offline"
    return devices


# Yeni tahta kaydet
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


# Kayıtlı tahta bilgilerini güncelle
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
# Kayıtlı tahtaya özel ajan anahtarı oluştur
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

    token, token_hash = create_agent_token()

    cihaz.agent_token_hash = token_hash

    db.commit()

    return {
        "device_id": cihaz.id,
        "board_name": cihaz.board_name,
        "agent_token": token,
        "message": "Ajan anahtarı oluşturuldu. Bu anahtarı güvenli bir yere kaydedin.",
    }

# Tahta ajanından güvenli bağlantı bilgisi al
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
# Tahta adlarının JSON yedeğini oluştur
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


# MAC adreslerine göre tahta adlarını geri yükle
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
app.include_router(operations_router)

# Web panelinin statik dosyalarını sun
if FRONTEND_DIR.exists():
    app.mount(
        "/",
        StaticFiles(directory=FRONTEND_DIR, html=True),
        name="frontend",
    )
