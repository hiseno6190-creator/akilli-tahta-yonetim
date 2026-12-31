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


def make_payload(mac, code):
    return {
        "mac_address": mac,
        "device_id": str(uuid.uuid4()),
        "enrollment_code": code,
        "agent_version": "1.8.0",
        "public_key": "A" * 43 + "=",
    }


def test_enrollment_issues_token_and_code_is_single_use(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:71",
        "Kayıt Test Tahtası",
    )

    code = create_code(client, board_id)

    payload = make_payload(
        "AA:BB:CC:DD:EE:71",
        code,
    )

    first = client.post("/agent/enroll", json=payload)

    assert first.status_code == 200
    assert first.json()["agent_token"]
    assert first.json()["device_id"] == payload["device_id"]

    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()

        assert device.device_id == payload["device_id"]
        assert device.agent_token_hash
        assert device.public_key == payload["public_key"]
        assert device.agent_token_hash != first.json()["agent_token"]
        assert device.enrollment_code_hash is None
        assert device.enrollment_expires_at is None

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
        json=make_payload(
            "AA:BB:CC:DD:EE:73",
            code,
        ),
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
        json=make_payload(
            "AA:BB:CC:DD:EE:74",
            code,
        ),
    )

    assert response.status_code == 410


def test_same_device_id_cannot_be_registered_to_two_boards(monkeypatch):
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

    shared_device_id = str(uuid.uuid4())

    first_payload = make_payload(
        "AA:BB:CC:DD:EE:75",
        create_code(client, first_board),
    )
    first_payload["device_id"] = shared_device_id

    first_response = client.post(
        "/agent/enroll",
        json=first_payload,
    )

    assert first_response.status_code == 200

    second_payload = make_payload(
        "AA:BB:CC:DD:EE:76",
        create_code(client, second_board),
    )
    second_payload["device_id"] = shared_device_id

    second_response = client.post(
        "/agent/enroll",
        json=second_payload,
    )

    assert second_response.status_code == 409


def test_enrollment_rejects_invalid_mac(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:77",
        "MAC Biçim Testi",
    )

    response = client.post(
        "/agent/enroll",
        json=make_payload(
            "invalid-mac",
            create_code(client, board_id),
        ),
    )

    assert response.status_code == 422


def test_enrollment_requires_public_key(monkeypatch):
    client = setup_client(monkeypatch)

    board_id = create_board(
        client,
        "AA:BB:CC:DD:EE:78",
        "Anahtarsız Kayıt Testi",
    )

    payload = make_payload(
        "AA:BB:CC:DD:EE:78",
        create_code(client, board_id),
    )

    payload.pop("public_key")
    response = client.post(
        "/agent/enroll",
        json=payload,
    )

    assert response.status_code == 422
