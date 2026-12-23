import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


# Windows'ta okul verilerini kullanıcının uygulama
# verileri klasöründe sakla.
if os.name == "nt":
    DATA_DIR = Path(os.getenv("APPDATA", Path.home()))
    DATA_DIR = DATA_DIR / "AkilliTahtaYonetim"
else:
    DATA_DIR = Path.home() / ".akilli-tahta-yonetim"

DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DATA_DIR / 'akilli_tahta.db'}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
