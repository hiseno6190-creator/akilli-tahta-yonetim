
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

import models
from databases import Base, engine, get_db
from models import Device
from schemas import DeviceCreate, DeviceUpdate, DeviceResponse


# Veritabanı tablolarını oluştur
Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="Akıllı Tahta Yönetim Sistemi API",
    description="Okuldaki yetkili akıllı tahtaların yönetim sunucusu.",
    version="0.1.0",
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
    return {
        "uygulama": "Akıllı Tahta Yönetim Sistemi",
        "durum": "çalışıyor",
        "surum": "0.1.0",
    }


@app.get("/health")
def saglik_kontrolu():
    return {
        "durum": "healthy",
        "sunucu": "aktif",
    }


# Kayıtlı tüm tahtaları listele
@app.get("/devices", response_model=list[DeviceResponse])
def cihazlari_listele(db: Session = Depends(get_db)):
    return db.query(Device).order_by(Device.id).all()


# Yeni tahta kaydet
@app.post(
    "/devices",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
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
@app.put("/devices/{device_id}", response_model=DeviceResponse)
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

    if "board_name" in guncel_veriler and guncel_veriler["board_name"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Tahta adı boş bırakılamaz.",
        )

    for alan, deger in guncel_veriler.items():
        setattr(mevcut_cihaz, alan, deger)

    db.commit()
    db.refresh(mevcut_cihaz)

    return mevcut_cihaz
