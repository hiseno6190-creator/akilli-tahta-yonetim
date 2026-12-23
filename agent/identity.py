
import json
import os
import uuid
from pathlib import Path


def get_identity_path():
    """Tahtaya ait kalıcı kimlik dosyasının konumu."""
    return Path("/var/lib/akilli-tahta-agent/identity.json")


def get_or_create_device_id(identity_path=None):
    """
    İlk çalışmada benzersiz kimlik oluşturur.
    Sonraki çalışmalarda aynı kimliği kullanır.
    """
    path = Path(identity_path or get_identity_path())

    if path.exists():
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        device_id = data.get("device_id")

        if not isinstance(device_id, str):
            raise ValueError("Cihaz kimliği dosyası geçersiz.")

        try:
            uuid.UUID(device_id)
        except ValueError as error:
            raise ValueError("Cihaz kimliği geçersiz.") from error

        return device_id

    path.parent.mkdir(parents=True, exist_ok=True)

    device_id = str(uuid.uuid4())

    temporary_path = path.with_suffix(".tmp")

    with temporary_path.open("x", encoding="utf-8") as file:
        json.dump({"device_id": device_id}, file)
        file.write("\n")

    os.chmod(temporary_path, 0o600)
    temporary_path.replace(path)

    return device_id
