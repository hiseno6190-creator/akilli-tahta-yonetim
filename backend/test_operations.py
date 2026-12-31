
import uuid
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from databases import Base, get_db
from main import app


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
        headers={
            "Authorization": f"Bearer {ADMIN_TOKEN}",
        },
    ) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=TEST_ENGINE)


def register_verified_board(
    client,
    mac_address="AA:BB:CC:DD:EE:81",
    operating_system="Pardus",
):
    created = client.post(
        "/devices",
        json={
            "mac_address": mac_address,
            "board_name": "PXE Test Tahtası",
        },
    )

    assert created.status_code == 201

    board_id = created.json()["id"]

    token_response = client.post(
        f"/devices/{board_id}/agent-token"
    )

    assert token_response.status_code == 200

    agent_token = token_response.json()["agent_token"]
    device_uuid = str(uuid.uuid4())

    heartbeat = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "device_id": device_uuid,
            "mac_address": mac_address,
            "operating_system": operating_system,
            "agent_version": "1.6.0",
        },
    )

    assert heartbeat.status_code == 200

    return board_id, device_uuid, agent_token


def test_restart_pxe_queue_claim_and_result(client):
    board_id, device_uuid, agent_token = register_verified_board(
        client
    )

    queued = client.post(
        "/operations",
        json={
            "devices": [board_id],
            "action": "restart_pxe",
        },
    )

    assert queued.status_code == 200
    assert queued.json()["count"] == 1

    history = client.get("/operations")
    assert history.status_code == 200

    operation = history.json()[0]

    assert operation["action"] == "restart_pxe"
    assert operation["state"] == "pending"
    assert operation["board_name"] == "PXE Test Tahtası"
    assert operation["mac_address"] == "AA:BB:CC:DD:EE:81"

    claimed = client.post(
        f"http://testserver:8001/agent/operations/{device_uuid}/claim",
        headers={"X-Agent-Token": agent_token},
    )

    assert claimed.status_code == 200
    assert claimed.json()["action"] == "restart_pxe"

    operation_id = claimed.json()["id"]

    message = "PXE ayarlandı. Yeniden başlatma planlandı."
    query = urlencode({
        "state": "accepted",
        "message": message,
    })

    reported = client.post(
        f"http://testserver:8001/agent/operations/{device_uuid}/{operation_id}/result?{query}",
        headers={"X-Agent-Token": agent_token},
    )

    assert reported.status_code == 200
    assert reported.json()["ok"] is True

    final_history = client.get("/operations")
    final_operation = final_history.json()[0]

    assert final_operation["state"] == "accepted"
    assert final_operation["result_message"] == message
    assert final_operation["claimed_at"] is not None
    assert final_operation["completed_at"] is not None


def test_restart_pxe_rejects_unverified_board(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:82",
            "board_name": "Doğrulanmamış Tahta",
        },
    )

    response = client.post(
        "/operations",
        json={
            "devices": [created.json()["id"]],
            "action": "restart_pxe",
        },
    )

    assert response.status_code == 403


def test_restart_pxe_rejects_windows_board(client):
    board_id, _, _ = register_verified_board(
        client,
        mac_address="AA:BB:CC:DD:EE:83",
        operating_system="Windows",
    )

    response = client.post(
        "/operations",
        json={
            "devices": [board_id],
            "action": "restart_pxe",
        },
    )

    assert response.status_code == 403


def test_claim_rejects_wrong_agent_token(client):
    _, device_uuid, _ = register_verified_board(
        client,
        mac_address="AA:BB:CC:DD:EE:84",
    )

    response = client.post(
        f"http://testserver:8001/agent/operations/{device_uuid}/claim",
        headers={"X-Agent-Token": "wrong-token"},
    )

    assert response.status_code == 401


def test_restart_pxe_requires_admin_token(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:85",
            "board_name": "Yetki Test Tahtası",
        },
    )

    response = client.post(
        "/operations",
        headers={"Authorization": ""},
        json={
            "devices": [created.json()["id"]],
            "action": "restart_pxe",
        },
    )

    assert response.status_code == 401


def test_wol_setting_is_disabled_by_default(client):
    response = client.get("/settings/wol")
    assert response.status_code == 200
    assert response.json() == {"enabled": False}


def test_wol_setting_can_be_enabled_and_persists(client):
    enabled = client.put("/settings/wol", json={"enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True

    read_back = client.get("/settings/wol")
    assert read_back.status_code == 200
    assert read_back.json() == {"enabled": True}

    disabled = client.put("/settings/wol", json={"enabled": False})
    assert disabled.status_code == 200
    assert client.get("/settings/wol").json() == {"enabled": False}


def test_wake_requires_explicit_server_setting(client, monkeypatch):
    board = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:91",
            "board_name": "Wake Test Tahtası",
        },
    )
    board_id = board.json()["id"]

    blocked = client.post(
        "/operations",
        json={"devices": [board_id], "action": "wake"},
    )
    assert blocked.status_code == 403
    assert "Wake-on-LAN" in blocked.json()["detail"]

    import operations
    sent_packets = []
    monkeypatch.setattr(
        operations,
        "send_wake_packet",
        lambda mac: sent_packets.append(mac),
    )
    client.put("/settings/wol", json={"enabled": True})

    enabled = client.post(
        "/operations",
        json={"devices": [board_id], "action": "wake"},
    )
    assert enabled.status_code == 200
    assert sent_packets == ["AA:BB:CC:DD:EE:91"]
    assert client.get("/operations").json()[0]["state"] == "sent"
