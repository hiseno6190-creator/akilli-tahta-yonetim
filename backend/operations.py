
"""Authenticated, persistent power-operation queue."""

from datetime import datetime, timezone
import os
import re
import socket
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, DateTime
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
    action = Column(String(20), nullable=False)
    state = Column(String(20), default="pending")
    due = Column(DateTime, nullable=False)


Base.metadata.create_all(bind=engine)


class Order(BaseModel):
    devices: list[int] = Field(min_length=1, max_length=200)
    action: Literal[
    "wake",
    "shutdown",
    "restart",
    "configure_wol",
    "prepare_pxe",
    ]
    due: datetime | None = None


def send_wake_packet(mac_address: str):
    """Geçerli MAC adresine Wake-on-LAN paketi gönder."""

    if not re.fullmatch(
        r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}",
        mac_address,
    ):
        raise ValueError("Geçersiz MAC adresi.")

    mac_bytes = bytes.fromhex(mac_address.replace(":", ""))
    packet = b"\xff" * 6 + mac_bytes * 16

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM,
    ) as sock:
        sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_BROADCAST,
            1,
        )
        sock.sendto(packet, ("255.255.255.255", 9))


@router.post(
    "/operations",
    dependencies=[Depends(verify_admin_token)],
)
def enqueue(order: Order, db: Session = Depends(get_db)):

    devices = (
        db.query(Device)
        .filter(Device.id.in_(set(order.devices)))
        .all()
    )

    if len(devices) != len(set(order.devices)):
        raise HTTPException(404, "Tahta bulunamadı")

    # Kapatma ve yeniden başlatma yalnızca
    # doğrulanmış, çevrimiçi Pardus tahtalarında yapılabilir.
    if order.action in (
    "shutdown",
    "restart",
    "configure_wol",
    "prepare_pxe",
):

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

    # Wake-on-LAN yalnızca sunucuda açıkça etkinleştirilirse çalışır.
    if (
        order.action == "wake"
        and os.getenv("AKILLI_TAHTA_WOL_ENABLED") != "1"
    ):
        raise HTTPException(
            403,
            "Wake-on-LAN güvenlik nedeniyle kapalı. "
            "Sunucu ayarından açıkça etkinleştirilmelidir.",
        )

    if order.action == "wake" and order.due is not None:
        raise HTTPException(
            400,
            "Zamanlanmış açma henüz desteklenmiyor",
        )

    due = order.due or datetime.now(timezone.utc)

    if due.tzinfo is None:
        raise HTTPException(400, "Saat dilimi gerekli")

    for device in devices:

        state = "pending"

        if order.action == "wake":
            try:
                send_wake_packet(device.mac_address)
                state = "sent"
            except (OSError, ValueError):
                state = "failed"

        db.add(
            Operation(
                device=device.id,
                action=order.action,
                state=state,
                due=due.astimezone(timezone.utc).replace(
                    tzinfo=None
                ),
            )
        )

    db.commit()

    return {"message": "İşlemler kaydedildi"}


@router.get(
    "/operations",
    dependencies=[Depends(verify_admin_token)],
)
def history(db: Session = Depends(get_db)):

    return [
        {
            "id": operation.id,
            "device": operation.device,
            "action": operation.action,
            "state": operation.state,
            "due": operation.due.isoformat() + "Z",
        }
        for operation in (
            db.query(Operation)
            .order_by(Operation.id.desc())
            .limit(100)
        )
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
        raise HTTPException(401, "Geçersiz cihaz kimliği")

    if not is_verified_pardus_device(device):
        raise HTTPException(
            403,
            "Bu cihaz doğrulanmış ve çevrimiçi bir Pardus tahtası değil.",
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

    if not operation:
        return None

    count = (
        db.query(Operation)
        .filter_by(
            id=operation.id,
            state="pending",
        )
        .update({"state": "claimed"})
    )

    db.commit()

    if count:
        return {
            "id": operation.id,
            "action": operation.action,
        }

    return None


@router.post(
    "/agent/operations/{device_id}/{operation_id}/result"
)
def result(
    device_id: str,
    operation_id: int,
    state: Literal["accepted", "failed"],
    x_agent_token: str | None = Header(None),
    db: Session = Depends(get_db),
):

    device = authenticate(device_id, x_agent_token, db)

    count = (
        db.query(Operation)
        .filter_by(
            id=operation_id,
            device=device.id,
            state="claimed",
        )
        .update({"state": state})
    )

    db.commit()

    if not count:
        raise HTTPException(404, "İşlem bulunamadı")

    return {"ok": True}
