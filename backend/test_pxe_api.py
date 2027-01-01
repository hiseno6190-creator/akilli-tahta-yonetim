import hashlib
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
from pxe_boot_tickets import PxeBootTicket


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


def headers(token=SERVICE_TOKEN):
    return {"X-PXE-Service-Token": token}


def create_board(db, mac=MAC, **overrides):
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


def create_image(db, tmp_path, content=b"test ISO content"):
    image_id = str(uuid.uuid4())
    stored_filename = f"{image_id}.iso"

    image = ISOImage(
        image_id=image_id,
        filename="test.iso",
        stored_filename=stored_filename,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )

    db.add(image)
    db.commit()
    db.refresh(image)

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


def prepare_valid_board(db, tmp_path):
    device = create_board(db)
    image = create_image(db, tmp_path)
    deployment = create_deployment(db, device, image)
    return device, image, deployment


def authorize(client, mac=MAC):
    return client.post(
        "/pxe/authorize",
        headers=headers(),
        json={"mac_address": mac},
    )


def redeem(client, token, mac=MAC):
    return client.post(
        "/pxe/redeem",
        headers=headers(),
        json={
            "mac_address": mac,
            "boot_ticket": token,
        },
    )


def test_missing_service_token_rejected(client):
    response = client.post(
        "/pxe/authorize",
        json={"mac_address": MAC},
    )
    assert response.status_code == 401


def test_wrong_service_token_rejected(client):
    response = client.post(
        "/pxe/authorize",
        headers=headers("wrong-token"),
        json={"mac_address": MAC},
    )
    assert response.status_code == 401


def test_missing_server_token_configuration_returns_503(
    client,
    monkeypatch,
):
    monkeypatch.delenv("PXE_SERVICE_TOKEN")

    response = authorize(client)
    assert response.status_code == 503


def test_unregistered_board_rejected(client):
    data = authorize(client).json()
    assert data["authorized"] is False
    assert data["reason"] == "device_not_registered"


def test_invalid_mac_rejected(client):
    data = authorize(client, "FF:FF:FF:FF:FF:FF").json()
    assert data["authorized"] is False
    assert data["reason"] == "invalid_mac"


def test_offline_board_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_board(
            db,
            last_seen=(
                datetime.now(timezone.utc).replace(tzinfo=None)
                - timedelta(minutes=10)
            ),
        )
        image = create_image(db, tmp_path)
        create_deployment(db, device, image)

    data = authorize(client).json()
    assert data["authorized"] is False
    assert data["reason"] == "device_not_online_or_verified"


def test_agentless_registered_board_receives_initial_imaging_ticket(client, tmp_path):
    with TestingSessionLocal() as db:
        device = create_board(
            db,
            device_id=None,
            agent_token_hash=None,
            operating_system=None,
            last_seen=None,
        )
        image = create_image(db, tmp_path)
        deployment = create_deployment(db, device, image)
        expected_id = deployment.deployment_id

    data = authorize(client).json()
    assert data["authorized"] is True
    assert data["deployment_id"] == expected_id

    redeemed = redeem(client, data["boot_ticket"])
    assert redeemed.json()["authorized"] is True
    assert redeemed.json()["deployment_id"] == expected_id


@pytest.mark.parametrize(
    "identity",
    [
        {"device_id": str(uuid.uuid4()), "agent_token_hash": None},
        {"device_id": None, "agent_token_hash": "orphaned-token-hash"},
    ],
)
def test_partial_agent_identity_cannot_receive_pxe_ticket(client, tmp_path, identity):
    with TestingSessionLocal() as db:
        create_board(
            db,
            operating_system=None,
            last_seen=None,
            **identity,
        )
        create_image(db, tmp_path)
        device = db.query(Device).filter_by(mac_address=MAC).first()
        image = db.query(ISOImage).first()
        create_deployment(db, device, image)

    data = authorize(client).json()
    assert data["authorized"] is False
    assert data["reason"] == "partial_agent_identity"


def test_valid_board_receives_short_lived_ticket(client, tmp_path):
    with TestingSessionLocal() as db:
        _, _, deployment = prepare_valid_board(db, tmp_path)
        expected_id = deployment.deployment_id

    data = authorize(client).json()

    assert data["authorized"] is True
    assert data["deployment_id"] == expected_id
    assert data["expires_in_seconds"] == 120
    assert len(data["boot_ticket"]) >= 40
    assert "sha256" not in data
    assert "stored_filename" not in data
    assert "agent_token" not in str(data)
    assert "service_token" not in str(data)


def test_ticket_redeems_once_and_returns_manifest(client, tmp_path):
    with TestingSessionLocal() as db:
        _, image, deployment = prepare_valid_board(db, tmp_path)
        expected_image_id = image.image_id
        expected_deployment_id = deployment.deployment_id
        expected_sha256 = image.sha256
        expected_size = image.size_bytes

    issued = authorize(client).json()
    token = issued["boot_ticket"]

    response = redeem(client, token)

    assert response.status_code == 200
    data = response.json()
    assert data["authorized"] is True
    assert data["image_id"] == expected_image_id
    assert data["deployment_id"] == expected_deployment_id
    assert data["sha256"] == expected_sha256
    assert data["size_bytes"] == expected_size

    second_use = redeem(client, token)
    assert second_use.json()["authorized"] is False
    assert second_use.json()["reason"] == "invalid_expired_or_used_ticket"


def test_ticket_cannot_be_used_with_another_mac(client, tmp_path):
    with TestingSessionLocal() as db:
        prepare_valid_board(db, tmp_path)

    token = authorize(client).json()["boot_ticket"]

    wrong_mac = redeem(
        client,
        token,
        "AA:BB:CC:DD:EE:52",
    )

    assert wrong_mac.json()["authorized"] is False

    # Yanlış MAC denemesi doğru MAC için bileti tüketmemeli.
    correct_mac = redeem(client, token)
    assert correct_mac.json()["authorized"] is True


def test_ticket_is_stored_only_as_hash(client, tmp_path):
    with TestingSessionLocal() as db:
        prepare_valid_board(db, tmp_path)

    token = authorize(client).json()["boot_ticket"]

    with TestingSessionLocal() as db:
        ticket = db.query(PxeBootTicket).first()

        assert ticket is not None
        assert ticket.token_hash == hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()
        assert ticket.token_hash != token


def test_expired_ticket_rejected(client, tmp_path):
    with TestingSessionLocal() as db:
        prepare_valid_board(db, tmp_path)

    token = authorize(client).json()["boot_ticket"]

    with TestingSessionLocal() as db:
        ticket = db.query(PxeBootTicket).first()
        ticket.expires_at = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(seconds=1)
        )
        db.commit()

    response = redeem(client, token)
    assert response.json()["authorized"] is False


def test_new_ticket_invalidates_previous_ticket(client, tmp_path):
    with TestingSessionLocal() as db:
        prepare_valid_board(db, tmp_path)

    first = authorize(client).json()["boot_ticket"]
    second = authorize(client).json()["boot_ticket"]

    assert first != second

    old_response = redeem(client, first)
    assert old_response.json()["authorized"] is False

    new_response = redeem(client, second)
    assert new_response.json()["authorized"] is True



def test_pxe_service_can_download_only_the_authorized_iso(client, tmp_path):
    content = b"authorized PXE image bytes"
    with TestingSessionLocal() as db:
        _, image, deployment = prepare_valid_board(db, tmp_path)
        expected_deployment_id = deployment.deployment_id
        expected_sha256 = image.sha256

    # İstemci önce tek kullanımlık açılış biletini alıp tüketir.
    issued = authorize(client).json()
    redeemed = redeem(client, issued["boot_ticket"])
    assert redeemed.json()["authorized"] is True

    response = client.get(
        f"/pxe/image/{expected_deployment_id}",
        params={"mac_address": MAC},
        headers=headers(),
    )

    assert response.status_code == 200
    assert response.content == b"test ISO content"
    assert response.headers["x-image-sha256"] == expected_sha256
    assert response.headers["x-deployment-id"] == expected_deployment_id
    assert response.headers["cache-control"].startswith("no-store")


def test_pxe_image_download_rejects_wrong_mac_and_service_token(client, tmp_path):
    with TestingSessionLocal() as db:
        _, _, deployment = prepare_valid_board(db, tmp_path)
        deployment_id = deployment.deployment_id

    wrong_mac = client.get(
        f"/pxe/image/{deployment_id}",
        params={"mac_address": "AA:BB:CC:DD:EE:52"},
        headers=headers(),
    )
    assert wrong_mac.status_code == 403

    wrong_token = client.get(
        f"/pxe/image/{deployment_id}",
        params={"mac_address": MAC},
        headers=headers("wrong-token"),
    )
    assert wrong_token.status_code == 401
