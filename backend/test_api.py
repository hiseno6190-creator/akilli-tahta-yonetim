
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from databases import Base, get_db
from main import app


TEST_TOKEN = "test-secret-token"

# Testler için ayrı ve geçici veritabanı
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
    monkeypatch.setenv("ADMIN_API_TOKEN", TEST_TOKEN)

    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    with TestClient(
        app,
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=TEST_ENGINE)


def test_health_check(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["durum"] == "healthy"


def test_devices_requires_admin_token(client):
    response = client.get(
        "/devices",
        headers={"Authorization": ""},
    )

    assert response.status_code == 401


def test_devices_rejects_invalid_admin_token(client):
    response = client.get(
        "/devices",
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert response.status_code == 401


def test_device_registration(client):
    response = client.post(
        "/devices",
        json={
            "mac_address": "aa:bb:cc:dd:ee:01",
            "board_name": "5-A Tahtası",
            "operating_system": "Windows",
        },
    )

    assert response.status_code == 201
    assert response.json()["mac_address"] == "AA:BB:CC:DD:EE:01"
    assert response.json()["board_name"] == "5-A Tahtası"


def test_duplicate_mac_rejected(client):
    data = {
        "mac_address": "AA:BB:CC:DD:EE:02",
        "board_name": "6-A Tahtası",
    }

    first = client.post("/devices", json=data)
    second = client.post("/devices", json=data)

    assert first.status_code == 201
    assert second.status_code == 409


def test_invalid_mac_rejected(client):
    response = client.post(
        "/devices",
        json={
            "mac_address": "INVALID-MAC",
            "board_name": "7-A Tahtası",
        },
    )

    assert response.status_code == 422


def test_device_update(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:03",
            "board_name": "8-A Tahtası",
        },
    )

    device_id = created.json()["id"]

    response = client.put(
        f"/devices/{device_id}",
        json={"board_name": "8-B Tahtası"},
    )

    assert response.status_code == 200
    assert response.json()["board_name"] == "8-B Tahtası"


def test_device_not_found(client):
    response = client.put(
        "/devices/999",
        json={"board_name": "Bulunamayan Tahta"},
    )

    assert response.status_code == 404


def test_backup_and_restore(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:04",
            "board_name": "9-A Tahtası",
        },
    )

    device_id = created.json()["id"]

    backup_response = client.get("/devices/backup")
    assert backup_response.status_code == 200

    client.put(
        f"/devices/{device_id}",
        json={"board_name": "Geçici İsim"},
    )

    restore_response = client.post(
        "/devices/restore",
        json=backup_response.json(),
    )

    assert restore_response.status_code == 200
    assert restore_response.json()["updated"] == 1

    list_response = client.get("/devices")
    assert list_response.json()[0]["board_name"] == "9-A Tahtası"


def test_duplicate_mac_in_backup_rejected(client):
    backup = {
        "backup_version": 1,
        "created_at": "2026-12-22T10:00:00Z",
        "devices": [
            {
                "mac_address": "AA:BB:CC:DD:EE:05",
                "board_name": "10-A",
            },
            {
                "mac_address": "AA:BB:CC:DD:EE:05",
                "board_name": "10-B",
            },
        ],
    }

    response = client.post("/devices/restore", json=backup)

    assert response.status_code == 400


def test_restore_reports_unknown_mac(client):
    backup = {
        "backup_version": 1,
        "created_at": "2026-12-22T10:00:00Z",
        "devices": [
            {
                "mac_address": "AA:BB:CC:DD:EE:99",
                "board_name": "Bulunamayan Tahta",
            }
        ],
    }

    response = client.post("/devices/restore", json=backup)

    assert response.status_code == 200
    assert response.json()["updated"] == 0
    assert response.json()["not_found"] == 1


def test_invalid_backup_version_rejected(client):
    backup = {
        "backup_version": 99,
        "created_at": "2026-12-22T10:00:00Z",
        "devices": [],
    }

    response = client.post("/devices/restore", json=backup)

    assert response.status_code == 400
    assert response.json()["detail"] == "Desteklenmeyen yedek dosyası sürümü."
    def test_agent_token_and_heartbeat(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:10",
            "board_name": "Deneme Tahtası",
        },
    )

    device_id = created.json()["id"]

    token_response = client.post(
        f"/devices/{device_id}/agent-token"
    )

    assert token_response.status_code == 200

    agent_token = token_response.json()["agent_token"]
    assert agent_token

    heartbeat_response = client.post(
        "/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "mac_address": "AA:BB:CC:DD:EE:10",
            "ip_address": "192.168.1.10",
            "operating_system": "Pardus",
            "agent_version": "1.0.0",
        },
    )

    assert heartbeat_response.status_code == 200
    assert heartbeat_response.json()["durum"] == "connected"

    devices_response = client.get("/devices")
    device = devices_response.json()[0]

    assert device["status"] == "online"
    assert device["ip_address"] == "192.168.1.10"


def test_heartbeat_rejects_invalid_token(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:11",
            "board_name": "Güvenlik Test Tahtası",
        },
    )

    device_id = created.json()["id"]

    client.post(
        f"/devices/{device_id}/agent-token"
    )

    response = client.post(
        "/agent/heartbeat",
        headers={"X-Agent-Token": "wrong-token"},
        json={
            "mac_address": "AA:BB:CC:DD:EE:11",
            "agent_version": "1.0.0",
        },
    )

    assert response.status_code == 401


def test_heartbeat_rejects_unknown_board(client):
    response = client.post(
        "/agent/heartbeat",
        headers={"X-Agent-Token": "unknown-token"},
        json={
            "mac_address": "AA:BB:CC:DD:EE:99",
            "agent_version": "1.0.0",
        },
    )

    assert response.status_code == 404
