
from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String

from databases import Base


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)

    # Cihazın değişmeyen kimliği
    mac_address = Column(String(17), unique=True, nullable=False, index=True)

    # Yönetim panelinde görünecek tahta adı
    board_name = Column(String(100), nullable=False)

    # Cihaz bilgileri
    ip_address = Column(String(45), nullable=True)
    operating_system = Column(String(50), nullable=True)
    agent_version = Column(String(30), nullable=True)

    # Cihazın bağlantı durumu
    status = Column(String(20), default="offline", nullable=False)

    # Kayıt ve son bağlantı zamanları
    registered_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, nullable=True)
