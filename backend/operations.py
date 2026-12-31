"""Authenticated, persistent power and boot-operation queue."""

from datetime import datetime, timedelta, timezone
import os
import re
import socket
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, DateTime, Boolean, inspect, text
from sqlalchemy.orm import Session

from databases import Base, engine, get_db
from models import Device
from security import verify_admin_token, verify_agent_token
from device_policy import is_verified_pardus_device


router = APIRouter()


class Operation(Base):
    __tablename__ = "operations"

    id = Column(Integer, primary_key=True)
    device = Column(Integer, nullable=False)
    action = Column(String(30), nullable=False)
    state = Column(String(20), default="pending", nullable=False)
    due = Column(DateTime, nullable=False)
    result_message = Column(String(500), nullable=True)
    claimed_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class ServerSetting(Base):
    __tablename__ = "server_settings"

    key = Column(String(100), primary_key=True)
    value = Column(String(500), nullable=False)


Base.metadata.create_all(bind=engine)


def get_wol_enabled(db: Session) -> bool:
    setting = db.query(ServerSetting).filter_by(key="wol_enabled").first()
    return setting is not None and setting.value == "true"


class WakeOnLanSetting(BaseModel):
    enabled: bool


@router.get(
    "/settings/wol",
    dependencies=[Depends(verify_admin_token)],
)
def read_wol_setting(db: Session = Depends(get_db)):
    return {"enabled": get_wol_enabled(db)}


@router.put(
    "/settings/wol",
    dependencies=[Depends(verify_admin_token)],
)
def update_wol_setting(
    setting: WakeOnLanSetting,
    db: Session = Depends(get_db),
):
    row = db.query(ServerSetting).filter_by(key="wol_enabled").first()
    if row is None:
        row = ServerSetting(key="wol_enabled", value="true" if setting.enabled else "false")
        db.add(row)
    else:
        row.value = "true" if setting.enabled else "false"

    db.commit()
    return {"enabled": setting.enabled, "message": "Wake-on-LAN ayarı kaydedildi."}


def migrate_operation_columns():
    columns = {
        column["name"]
        for column in inspect(engine).get_columns("operations")
    }

    additions = {
        "result_message": "VARCHAR(500)",
        "claimed_at": "DATETIME",
        "completed_at": "DATETIME",
    }

    with engine.begin() as connection:
        for name, sql_type in additions.items():
            if name not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE operations ADD COLUMN {name} {sql_type}"
                    )
                )


migrate_operation_columns()


class Order(BaseModel):
    devices: list[int] = Field(min_length=1, max_length=200)
    action: Literal[
        "wake",
        "shutdown",
        "restart",
        "configure_wol",
        "prepare_pxe",
        "restart_pxe",
    ]
    due: datetime | None = None


def send_wake_packet(mac_address: str):
    if not re.fullmatch(
        r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}",
        mac_address or "",
    ):
        raise ValueError("Geçersiz MAC adresi.")

    mac_bytes = bytes.fromhex(mac_address.replace(":", ""))
    packet = b"\xff" * 6 + mac_bytes * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, ("255.255.255.255", 9))


def iso_utc(value):
    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc).isoformat()


@router.post(
    "/operations",
    dependencies=[Depends(verify_admin_token)],
)
def enqueue(order: Order, db: Session = Depends(get_db)):
    device_ids = sorted(set(order.devices))

    devices = (
        db.query(Device)
        .filter(Device.id.in_(device_ids))
        .all()
    )

    if len(devices) != len(device_ids):
        raise HTTPException(404, "Tahta bulunamadı.")

    protected_actions = {
        "shutdown",
        "restart",
        "configure_wol",
        "prepare_pxe",
        "restart_pxe",
    }

    if order.action in protected_actions:
        unverified_devices = [
            device
            for device in devices
            if not is_verified_pardus_device(device)
        ]

        if unverified_devices:
            names = ", ".join(
                f"{device.board_name} ({device.mac_address})"
                for device in unverified_devices
            )

            raise HTTPException(
                status_code=403,
                detail=(
                    "İşlem güvenlik nedeniyle engellendi. "
                    "Aşağıdaki tahtaların ajan bağlantısı, "
                    "MAC adresi ve Pardus doğrulaması tamamlanmalı: "
                    + names
                ),
            )

    if order.action == "wake" and not get_wol_enabled(db):
        raise HTTPException(
            status_code=403,
            detail=(
                "Wake-on-LAN güvenlik nedeniyle kapalı. "
                "Sunucu ayarından açıkça etkinleştirilmelidir."
            ),
        )

    if order.action == "wake" and order.due is not None:
        raise HTTPException(
            status_code=400,
            detail="Zamanlanmış açma henüz desteklenmiyor.",
        )

    due = order.due or datetime.now(timezone.utc)

    if due.tzinfo is None:
        raise HTTPException(
            status_code=400,
            detail="Saat dilimi gerekli.",
        )

    due_utc = due.astimezone(timezone.utc).replace(tzinfo=None)
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    operation_ids = []

    for device in devices:
        state = "pending"
        message = None
        completed_at = None

        if order.action == "wake":
            try:
                send_wake_packet(device.mac_address)
                state = "sent"
                message = "Wake-on-LAN paketi gönderildi."
            except (OSError, ValueError) as error:
                state = "failed"
                message = str(error)[:500]

            completed_at = now

        operation = Operation(
            device=device.id,
            action=order.action,
            state=state,
            due=due_utc,
            result_message=message,
            completed_at=completed_at,
        )

        db.add(operation)
        db.flush()
        operation_ids.append(operation.id)

    db.commit()

    return {
        "message": "İşlemler kaydedildi.",
        "count": len(operation_ids),
        "operation_ids": operation_ids,
    }


@router.get(
    "/operations",
    dependencies=[Depends(verify_admin_token)],
)
def history(db: Session = Depends(get_db)):
    rows = (
        db.query(Operation, Device)
        .outerjoin(Device, Device.id == Operation.device)
        .order_by(Operation.id.desc())
        .limit(200)
        .all()
    )

    return [
        {
            "id": operation.id,
            "device": operation.device,
            "board_name": (
                device.board_name if device else "Silinmiş tahta"
            ),
            "mac_address": (
                device.mac_address if device else None
            ),
            "action": operation.action,
            "state": operation.state,
            "due": iso_utc(operation.due),
            "claimed_at": iso_utc(operation.claimed_at),
            "completed_at": iso_utc(operation.completed_at),
            "result_message": operation.result_message,
        }
        for operation, device in rows
    ]


def authenticate(device_id, token, db):
    device = (
        db.query(Device)
        .filter_by(device_id=device_id)
        .first()
    )

    if (
        not device
        or not token
        or not device.agent_token_hash
        or not verify_agent_token(
            token,
            device.agent_token_hash,
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Geçersiz cihaz kimliği veya ajan anahtarı.",
        )

    if not is_verified_pardus_device(device):
        raise HTTPException(
            status_code=403,
            detail=(
                "Bu cihaz doğrulanmış ve çevrimiçi "
                "bir Pardus tahtası değil."
            ),
        )

    return device


@router.post("/agent/operations/{device_id}/claim")
def claim(
    device_id: str,
    x_agent_token: str | None = Header(None),
    db: Session = Depends(get_db),
):
    device = authenticate(device_id, x_agent_token, db)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_before = now - timedelta(minutes=5)

    (
        db.query(Operation)
        .filter(
            Operation.device == device.id,
            Operation.state == "claimed",
            Operation.claimed_at.isnot(None),
            Operation.claimed_at < stale_before,
        )
        .update(
            {
                "state": "failed",
                "result_message": (
                    "Ajan beş dakika içinde işlem sonucu bildirmedi."
                ),
                "completed_at": now,
            },
            synchronize_session=False,
        )
    )

    operation = (
        db.query(Operation)
        .filter(
            Operation.device == device.id,
            Operation.state == "pending",
            Operation.due <= now,
        )
        .order_by(Operation.id)
        .first()
    )

    if operation is None:
        db.commit()
        return None

    operation_id = operation.id
    action = operation.action

    count = (
        db.query(Operation)
        .filter_by(
            id=operation_id,
            state="pending",
        )
        .update(
            {
                "state": "claimed",
                "claimed_at": now,
            },
            synchronize_session=False,
        )
    )

    db.commit()

    if count != 1:
        return None

    return {
        "id": operation_id,
        "action": action,
    }


@router.post(
    "/agent/operations/{device_id}/{operation_id}/result"
)
def result(
    device_id: str,
    operation_id: int,
    state: Literal["accepted", "failed"],
    message: str | None = Query(default=None, max_length=500),
    x_agent_token: str | None = Header(None),
    db: Session = Depends(get_db),
):
    device = authenticate(device_id, x_agent_token, db)

    operation = (
        db.query(Operation)
        .filter_by(
            id=operation_id,
            device=device.id,
            state="claimed",
        )
        .first()
    )

    if operation is None:
        raise HTTPException(
            status_code=404,
            detail="İşlem bulunamadı veya daha önce sonuçlandırıldı.",
        )

    operation.state = state
    operation.result_message = (
        message.strip()[:500] if message else None
    )
    operation.completed_at = (
        datetime.now(timezone.utc).replace(tzinfo=None)
    )

    db.commit()

    return {"ok": True}


# ISO yükleme ve yönetim uçlarını ana işlem yönlendiricisine bağla.
from imaging import router as imaging_router

router.include_router(imaging_router)
from pxe_api import router as pxe_router

router.include_router(pxe_router)
