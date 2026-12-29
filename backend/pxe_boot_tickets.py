"""PXE için kısa ömürlü ve tek kullanımlık açılış biletleri."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    String,
    inspect,
    text,
)

from databases import Base, engine


BOOT_TICKET_TTL_SECONDS = 120


class PxeBootTicket(Base):
    __tablename__ = "pxe_boot_tickets"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)

    device_id = Column(Integer, nullable=False, index=True)
    mac_address = Column(String(17), nullable=False, index=True)

    deployment_id = Column(String(36), nullable=False, index=True)
    image_id = Column(String(36), nullable=False, index=True)

    created_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)


Base.metadata.create_all(bind=engine)


def ticket_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_ticket(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_boot_ticket(
    db,
    device,
    mac_address,
    deployment,
    image,
):
    """Önceki kullanılmamış biletleri geçersiz kılıp yeni bilet üretir."""

    now = ticket_now()

    db.query(PxeBootTicket).filter(
        PxeBootTicket.device_id == device.id,
        PxeBootTicket.deployment_id == deployment.deployment_id,
        PxeBootTicket.consumed_at.is_(None),
    ).update(
        {"consumed_at": now},
        synchronize_session=False,
    )

    token = secrets.token_urlsafe(32)

    ticket = PxeBootTicket(
        token_hash=hash_ticket(token),
        device_id=device.id,
        mac_address=mac_address,
        deployment_id=deployment.deployment_id,
        image_id=image.image_id,
        created_at=now,
        expires_at=now + timedelta(
            seconds=BOOT_TICKET_TTL_SECONDS
        ),
        consumed_at=None,
    )

    db.add(ticket)
    db.commit()

    return token, ticket.expires_at


def consume_boot_ticket(db, token, requested_mac):
    """Bileti MAC adresine bağlayarak atomik biçimde tek sefer tüketir."""

    if not isinstance(token, str) or not token:
        return None

    now = ticket_now()
    token_digest = hash_ticket(token)

    ticket = (
        db.query(PxeBootTicket)
        .filter(PxeBootTicket.token_hash == token_digest)
        .first()
    )

    if ticket is None:
        return None

    if ticket.mac_address != requested_mac:
        return None

    if ticket.expires_at <= now:
        return None

    updated = (
        db.query(PxeBootTicket)
        .filter(
            PxeBootTicket.id == ticket.id,
            PxeBootTicket.token_hash == token_digest,
            PxeBootTicket.mac_address == requested_mac,
            PxeBootTicket.consumed_at.is_(None),
            PxeBootTicket.expires_at > now,
        )
        .update(
            {"consumed_at": now},
            synchronize_session=False,
        )
    )

    db.commit()

    if updated != 1:
        return None

    db.refresh(ticket)
    return ticket
