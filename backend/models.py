from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    String,
    JSON,
    Boolean,
)

from databases import Base


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)

    mac_address = Column(
        String(17),
        unique=True,
        nullable=False,
        index=True,
    )

    device_id = Column(
        String(36),
        unique=True,
        nullable=True,
        index=True,
    )

    # Tahtanın Ed25519 açık anahtarı (Base64).
    # Özel anahtar kesinlikle sunucuya gönderilmez.
    public_key = Column(
        String(44),
        unique=True,
        nullable=True,
        index=True,
    )

    board_name = Column(String(100), nullable=False)

    ip_address = Column(String(45), nullable=True)
    operating_system = Column(String(50), nullable=True)
    agent_version = Column(String(30), nullable=True)

    status = Column(String(20), default="offline", nullable=False)

    agent_token_hash = Column(String(64), nullable=True)

    enrollment_code_hash = Column(String(64), nullable=True)
    enrollment_expires_at = Column(DateTime, nullable=True)

    registered_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, nullable=True)

    floor = Column(String(50), nullable=True)
    classroom = Column(String(80), nullable=True)

    telemetry = Column(JSON, nullable=True)

    client_cert_serial = Column(String(40), nullable=True, index=True)
    client_cert_expires_at = Column(DateTime, nullable=True)
    client_cert_revoked_at = Column(DateTime, nullable=True)
    client_auth_blocked = Column(Boolean, default=False, nullable=False)

    @property
    def agent_configured(self):
        return bool(self.agent_token_hash)

    @property
    def device_id_configured(self):
        return bool(self.device_id)

    @property
    def public_key_configured(self):
        return bool(self.public_key)


class EnrollmentChallenge(Base):
    __tablename__ = "agent_enrollment_challenges"
    challenge_id = Column(String(64), primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    consumed = Column(Boolean, default=False, nullable=False)


class RevokedClientCertificate(Base):
    __tablename__ = "revoked_client_certificates"

    id = Column(Integer, primary_key=True)
    serial = Column(String(40), unique=True, nullable=False, index=True)
    device_id = Column(String(36), nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=False)
