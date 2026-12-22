
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
