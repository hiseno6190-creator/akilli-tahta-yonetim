
from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, JSON

from databases import Base


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)

    # Cihazın fiziksel MAC adresi
    mac_address = Column(String(17), unique=True, nullable=False, index=True)

    # Tahtanın benzersiz UUID kimliği
    device_id = Column(String(36), unique=True, nullable=True, index=True)

    # Yönetim panelinde görünecek tahta adı
    board_name = Column(String(100), nullable=False)

    # Cihaz bilgileri
    ip_address = Column(String(45), nullable=True)
    operating_system = Column(String(50), nullable=True)
    agent_version = Column(String(30), nullable=True)

    # Cihazın bağlantı durumu
    status = Column(String(20), default="offline", nullable=False)

    # Ajan anahtarının kendisi değil, yalnızca özeti saklanır
    agent_token_hash = Column(String(64), nullable=True)

    # Kayıt ve son bağlantı zamanları
    registered_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, nullable=True)

    floor = Column(String(50), nullable=True)
    classroom = Column(String(80), nullable=True)

    telemetry = Column(JSON, nullable=True)

    @property
    def agent_configured(self):
        """Bu tahta için ajan anahtarı oluşturulmuş mu?"""
        return bool(self.agent_token_hash)
