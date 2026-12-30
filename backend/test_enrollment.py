from datetime import datetime, timedelta, timezone
import base64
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


def make_public_key(seed):
    raw = bytes([seed]) * 32
    return base64.b64encode(raw).decode("ascii")


def create_board(client, mac, name):
    response = client.post(
        "/devices",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        json={
            "mac_address": mac,
            "board_name": name,
        },
    )

    assert response.status_code == 201
    return response.json()["id"]


def create_code(client, board_id):
    response = client.post(
        f"/devices/{board_id}/enrollment-code",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    )

    assert response.status_code == 200
    return response.json()["enrollment_code"]


def test_enrollment_saves_public_key_and_code_is_single_use(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:71",
        "Kayıt Test Tahtası",
    )

    code = create_code(client, board_id)
    public_key = make_public_key(1)

    payload = {
        "mac_address": "AA:BB:CC:DD:EE:71",
        "device_id": str(uuid.uuid4()),
        "public_key": public_key,
        "enrollment_code": code,
        "agent_version": "1.7.0",
    }

    first = client.post("/agent/enroll", json=payload)

    assert first.status_code == 200
    assert first.json()["agent_token"]

    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()
        assert device.public_key == public_key

    second = client.post("/agent/enroll", json=payload)
    assert second.status_code == 403


def test_enrollment_rejects_wrong_mac(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:72",
        "MAC Test Tahtası",
    )

    code = create_code(client, board_id)

    response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:73",
            "device_id": str(uuid.uuid4()),
            "public_key": make_public_key(2),
            "enrollment_code": code,
            "agent_version": "1.7.0",
        },
    )

    assert response.status_code == 404


def test_enrollment_rejects_expired_code(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:74",
        "Süre Test Tahtası",
    )

    code = create_code(client, board_id)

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
            "public_key": make_public_key(3),
            "enrollment_code": code,
            "agent_version": "1.7.0",
        },
    )

    assert response.status_code == 410


def test_same_public_key_cannot_be_registered_to_two_boards(monkeypatch):
    client = setup_client(monkeypatch)

    first_board = create_board(
        client,
        "AA:BB:CC:DD:EE:75",
        "Birinci Tahta",
    )

    second_board = create_board(
        client,
        "AA:BB:CC:DD:EE:76",
        "İkinci Tahta",
    )

    shared_key = make_public_key(4)

    first_response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:75",
            "device_id": str(uuid.uuid4()),
            "public_key": shared_key,
            "enrollment_code": create_code(client, first_board),
            "agent_version": "1.7.0",
        },
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:76",
            "device_id": str(uuid.uuid4()),
            "public_key": shared_key,
            "enrollment_code": create_code(client, second_board),
            "agent_version": "1.7.0",
        },
    )

    assert second_response.status_code == 409


def test_enrollment_rejects_invalid_public_key(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:77",
        "Anahtar Test Tahtası",
    )

    response = client.post(
        "/agent/enroll",
        json={
            "mac_address": "AA:BB:CC:DD:EE:77",
            "device_id": str(uuid.uuid4()),
            "public_key": "invalid",
            "enrollment_code": create_code(client, board_id),
            "agent_version": "1.7.0",
        },
    )

    assert response.status_code == 422
