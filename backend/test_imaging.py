
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from databases import Base, get_db
from main import app
from imaging import ISOImage


ADMIN_TOKEN = "test-admin-token"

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
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", ADMIN_TOKEN)

    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    with TestClient(
        app,
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    ) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=TEST_ENGINE)


def create_iso(tmp_path=None, monkeypatch=None):
    import imaging

    if tmp_path is not None:
        monkeypatch.setattr(imaging, "ISO_DIR", tmp_path)
        (tmp_path / "test.iso").write_bytes(b"test ISO content")

    image_id = str(uuid.uuid4())

    with TestingSessionLocal() as db:
        image = ISOImage(
            image_id=image_id,
            filename="test.iso",
            stored_filename="test.iso",
            size_bytes=1024,
            sha256="a" * 64,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(image)
        db.commit()

    return image_id


def create_board(client, mac, operating_system="Pardus"):
    response = client.post(
        "/devices",
        json={
            "mac_address": mac,
            "board_name": "İmaj Test Tahtası",
        },
    )
    assert response.status_code == 201

    board_id = response.json()["id"]

    token_response = client.post(
        f"/devices/{board_id}/agent-token"
    )
    assert token_response.status_code == 200

    token = token_response.json()["agent_token"]
    device_uuid = str(uuid.uuid4())

    heartbeat = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": token},
        json={
            "device_id": device_uuid,
            "mac_address": mac,
            "operating_system": operating_system,
            "agent_version": "1.7.0",
        },
    )
    assert heartbeat.status_code == 200

    return board_id, device_uuid, token


def test_deployment_requires_admin(client):
    image_id = create_iso()

    response = client.post(
        "/imaging/deployments",
        headers={"Authorization": ""},
        json={"image_id": image_id, "devices": [1]},
    )

    assert response.status_code == 401


def test_deployment_rejects_unverified_board(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, _, _ = create_board(
        client,
        "AA:BB:CC:DD:EE:91",
    )

    # Ajan kimliği tam olsa da cihazın heartbeat/Pardus doğrulaması yok.
    from models import Device
    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()
        device.last_seen = None
        device.operating_system = None
        db.commit()

    response = client.post(
        "/imaging/deployments",
        json={
            "image_id": image_id,
            "devices": [board_id],
        },
    )

    assert response.status_code == 403


def test_deployment_authorizes_agentless_registered_board(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:97",
            "board_name": "İlk Kurulum Tahtası",
        },
    )
    assert created.status_code == 201

    response = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [created.json()["id"]]},
    )

    assert response.status_code == 200
    assert response.json()["count"] == 1


def test_deployment_rejects_partial_agent_identity(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)
    board_id, _, _ = create_board(client, "AA:BB:CC:DD:EE:98")

    from models import Device
    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()
        device.device_id = None
        db.commit()

    response = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    assert response.status_code == 403


def test_deployment_authorizes_verified_board(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, _, _ = create_board(
        client,
        "AA:BB:CC:DD:EE:92",
    )

    response = client.post(
        "/imaging/deployments",
        json={
            "image_id": image_id,
            "devices": [board_id],
        },
    )

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["deployments"][0]["state"] == "authorized"


def test_deployment_blocks_duplicate_active_board(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, _, _ = create_board(
        client,
        "AA:BB:CC:DD:EE:93",
    )

    first = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    assert first.status_code == 200

    second = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    assert second.status_code == 409


def test_deployment_cancel_only_before_boot(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, _, _ = create_board(
        client,
        "AA:BB:CC:DD:EE:94",
    )

    created = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    deployment_id = created.json()["deployments"][0]["id"]

    cancelled = client.post(
        f"/imaging/deployments/{deployment_id}/cancel"
    )

    assert cancelled.status_code == 200
    assert cancelled.json()["deployment"]["state"] == "cancelled"


def test_agent_status_requires_correct_board_token(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, device_uuid, token = create_board(
        client,
        "AA:BB:CC:DD:EE:95",
    )

    created = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    deployment_id = created.json()["deployments"][0]["id"]

    response = client.post(
        f"http://testserver:8001/imaging/agent/{device_uuid}/deployments/{deployment_id}/status",
        headers={"X-Agent-Token": "wrong-token"},
        json={"state": "booting"},
    )

    assert response.status_code == 401

    accepted = client.post(
        f"http://testserver:8001/imaging/agent/{device_uuid}/deployments/{deployment_id}/status",
        headers={"X-Agent-Token": token},
        json={"state": "booting"},
    )

    assert accepted.status_code == 200
    assert accepted.json()["deployment"]["state"] == "booting"


def test_agent_status_rejects_invalid_transition(
    client,
    tmp_path,
    monkeypatch,
):
    image_id = create_iso(tmp_path, monkeypatch)

    board_id, device_uuid, token = create_board(
        client,
        "AA:BB:CC:DD:EE:96",
    )

    created = client.post(
        "/imaging/deployments",
        json={"image_id": image_id, "devices": [board_id]},
    )

    deployment_id = created.json()["deployments"][0]["id"]

    response = client.post(
        f"http://testserver:8001/imaging/agent/{device_uuid}/deployments/{deployment_id}/status",
        headers={"X-Agent-Token": token},
        json={"state": "completed", "progress_percent": 100},
    )

    assert response.status_code == 409
