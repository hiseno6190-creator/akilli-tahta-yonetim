import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import hashlib

if os.name == "nt":
    CONFIG_DIR = Path(os.getenv("APPDATA", Path.home()))
    CONFIG_DIR = CONFIG_DIR / "AkilliTahtaYonetim"
else:
    CONFIG_DIR = Path.home() / ".akilli-tahta-yonetim"

CONFIG_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = CONFIG_DIR / ".env"

# Önce bilgisayardaki yerel ayar dosyasını oku.
if CONFIG_FILE.exists():
    load_dotenv(CONFIG_FILE)
else:
    # Geliştirme ortamında eski konumu da destekle.
    BASE_DIR = Path(__file__).resolve().parent
    load_dotenv(BASE_DIR / ".env")


bearer_scheme = HTTPBearer(auto_error=False)


def verify_admin_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
):
    expected_token = os.getenv("ADMIN_API_TOKEN")

    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Yönetici erişim anahtarı sunucuda tanımlanmamış.",
        )

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yönetici kimlik doğrulaması gerekli.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not secrets.compare_digest(
        credentials.credentials,
        expected_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Geçersiz yönetici erişim anahtarı.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return True
def hash_agent_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def create_agent_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    token_hash = hash_agent_token(token)

    return token, token_hash


def verify_agent_token(
    token: str,
    stored_hash: str,
) -> bool:
    token_hash = hash_agent_token(token)

    return secrets.compare_digest(
        token_hash,
        stored_hash,
    )
