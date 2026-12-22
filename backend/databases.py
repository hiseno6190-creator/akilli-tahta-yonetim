
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Veritabanı dosyasının konumu
BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = f"sqlite:///{BASE_DIR / 'akilli_tahta.db'}"

# SQLite bağlantısı
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# Veritabanı oturumları
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

# Veri modellerinin temel sınıfı
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
