
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from databases import Base, get_db
from main import app
from models import Device
from imaging import ISOImage, ImageDeployment


SERVICE_TOKEN = "test-pxe-service-secret"
MAC = "AA:BB:CC:DD:EE:51"

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=TEST_ENGINE,
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("PXE_SERVICE_TOKEN", SERVICE_TOKEN)

    import imaging
    monkeypatch.setattr(imaging, "ISO_DIR", tmp_path)

    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    with TestClient(app) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=TEST_ENGINE)


def service_headers(token=SERVICE_TOKEN):
    return {"X-PXE-Service-Token": token}


def create_device(db, mac=MAC, **overrides):
    values = {
        "mac_address": mac,
        "device_id": str(uuid.uuid4()),
        "board_name": "PXE Test Tahtası",
        "operating_system": "Pardus",
        "status": "online",
        "agent_token_hash": "test-agent-token-hash",
        "last_seen": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    values.update(overrides)

    device = Device(**values)
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def create_image(db, tmp_path, content=b"test ISO content", **overrides):
    image_id = str(uuid.uuid4())
    stored_filename = f"{image_id}.iso"

    values = {
        "image_id": image_id,
        "filename": "test.iso",
        "stored_filename": stored_filename,
        "size_bytes": len(content),
        "sha256": "a" * 64,
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    values.update(overrides)

    image = ISOImage(**values)
    db.add(image)
    db.commit()
    db.refresh(image)

    if stored_filename:
        (tmp_path / stored_filename).write_bytes(content)

    return image


def create_deployment(db, device, image, **overrides):
    values = {
        "deployment_id": str(uuid.uuid4()),
        "image_id": image.image_id,
        "device_id": device.id,
        "mac_address": device.mac_address,
        "board_name": device.board_name,
        "image_filename": image.filename,
        "state": "authorized",
        "progress_percent": 0,
        "bytes_written": 0,
        "total_bytes": image.size_bytes,
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "authorized_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    values.update(overrides)

    deployment = ImageDeployment(**values)
    db.add(deployment)
    db.commit()
    db.refresh(deployment)
    return deployment


def test_missing_service_token_rejected(client):
    response = client.post(
        "/pxe/authorize",
        json={"mac_address": MAC},
    )
    assert response.status_code == 401


def test_wrong_service_token_rejected(client):
    response = client.post(
        "/pxe/authorize",
        headers=service_headers("wrong-token"),
        json={"mac_address": MAC},
    )
    assert response.status_code == 401


def test_missing_server_token_configuration_returns_503(
    client,
    monkeypatch,
):
    monkeypatch.delenv("PXE_SERVICE_TOKEN")

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )
    assert response.status_code == 503


def test_unregistered_board_rejected(client):
    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.status_code == 200
    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "device_not_registered"


def test_invalid_mac_rejected(client):
    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": "FF:FF:FF:FF:FF:FF"},
    )

    assert response.status_code == 200
    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "invalid_mac"


def test_unverified_board_rejected(client):
    with TestingSessionLocal() as db:
        create_device(
            db,
            last_seen=datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(minutes=10),
        )

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "device_not_online_or_verified"


def test_missing_active_deployment_rejected(client):
    with TestingSessionLocal() as db:
        create_device(db)

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "deployment_not_found"


def test_multiple_active_deployments_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_device(db)
        image = create_image(db, tmp_path)

        create_deployment(db, device, image)
        create_deployment(
            db,
            device,
            image,
            deployment_id=str(uuid.uuid4()),
        )

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "multiple_active_deployments"


def test_missing_iso_record_rejected(client):
    with TestingSessionLocal() as db:
        device = create_device(db)

        deployment = ImageDeployment(
            deployment_id=str(uuid.uuid4()),
            image_id=str(uuid.uuid4()),
            device_id=device.id,
            mac_address=device.mac_address,
            board_name=device.board_name,
            image_filename="missing.iso",
            state="authorized",
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            authorized_at=datetime.now(timezone.utc).replace(tzinfo=None),
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(deployment)
        db.commit()

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "image_not_found"


def test_missing_iso_file_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_device(db)
        image = create_image(db, tmp_path)
        (tmp_path / image.stored_filename).unlink()

        create_deployment(db, device, image)

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "image_file_missing"


def test_iso_path_outside_storage_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_device(db)
        image = create_image(
            db,
            tmp_path,
            stored_filename="../outside.iso",
        )
        create_deployment(db, device, image)

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "image_file_missing"


def test_iso_size_mismatch_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_device(db)
        image = create_image(
            db,
            tmp_path,
            size_bytes=999,
        )
        create_deployment(db, device, image)

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "image_size_mismatch"


def test_valid_board_receives_authorization_manifest(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_device(db)
        image = create_image(db, tmp_path)
        deployment = create_deployment(db, device, image)

        expected_deployment_id = deployment.deployment_id
        expected_image_id = image.image_id
        expected_size = image.size_bytes
        expected_filename = image.filename
        expected_stored_filename = image.stored_filename
        expected_sha256 = image.sha256

    response = client.post(
        "/pxe/authorize",
        headers=service_headers(),
        json={"mac_address": MAC},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["authorized"] is True
    assert data["deployment_id"] == expected_deployment_id
    assert data["image_id"] == expected_image_id
    assert data["filename"] == expected_filename
    assert data["stored_filename"] == expected_stored_filename
    assert data["size_bytes"] == expected_size
    assert data["sha256"] == expected_sha256

    assert "agent_token" not in data
    assert "service_token" not in data
    assert "PXE_SERVICE_TOKEN" not in str(data)
