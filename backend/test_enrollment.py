
from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from databases import Base, get_db
from main import app
from models import Device


TEST_TOKEN = "test-secret-token"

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


def setup_client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", TEST_TOKEN)

    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    return TestClient(app)


def test_enrollment_code_is_single_use(monkeypatch):
    client = setup_client(monkeypatch)

    created = client.post(
        "/devices",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        json={
            "mac_address": "AA:BB:CC:DD:EE:71",
            "board_name": "Kayıt Test Tahtası",
        },
    )

    assert created.status_code == 201
    board_id = created.json()["id"]

    code_response = client.post(
        f"/devices/{board_id}/enrollment-code",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    )

    assert code_response.status_code == 200
    code = code_response.json()["enrollment_code"]

    payload = {
        "mac_address": "AA:BB:CC:DD:EE:71",
        "device_id": str(uuid.uuid4()),
        "enrollment_code": code,
        "agent_version": "1.5.0",
    }

    first = client.post("/agent/enroll", json=payload)

    assert first.status_code == 200
    assert first.json()["agent_token"]

    second = client.post("/agent/enroll", json=payload)

    assert second.status_code == 403


def test_enrollment_rejects_wrong_mac(monkeypatch):
    client = setup_client(monkeypatch)

    created = client.post(
        "/devices",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        json={
            "mac_address": "AA:BB:CC:DD:EE:72",
            "board_name": "MAC Test Tahtası",
        },
    )

    board_id = created.json()["id"]

    code_response = client.post(
        f"/devices/{board_id}/enrollment-code",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    )

    code = code_response.json()["enrollment_code"]

    response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:73",
            "device_id": str(uuid.uuid4()),
            "enrollment_code": code,
            "agent_version": "1.5.0",
        },
    )

    assert response.status_code == 404


def test_enrollment_rejects_expired_code(monkeypatch):
    client = setup_client(monkeypatch)

    created = client.post(
        "/devices",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        json={
            "mac_address": "AA:BB:CC:DD:EE:74",
            "board_name": "Süre Test Tahtası",
        },
    )

    board_id = created.json()["id"]

    code_response = client.post(
        f"/devices/{board_id}/enrollment-code",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    )

    code = code_response.json()["enrollment_code"]

    from security import hash_agent_token

    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()
        device.enrollment_expires_at = (
            datetime.now(timezone.utc) - timedelta(minutes=1)
        )
        db.commit()

    response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:74",
            "device_id": str(uuid.uuid4()),
            "enrollment_code": code,
            "agent_version": "1.5.0",
        },
    )

    assert response.status_code == 410
