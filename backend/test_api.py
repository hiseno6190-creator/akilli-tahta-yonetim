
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


def test_ca_certificate_download_requires_admin_token(client):
    response = client.get(
        "/security/ca-certificate",
        headers={"Authorization": ""},
    )

    assert response.status_code == 401


def test_ca_certificate_download(client, tmp_path, monkeypatch):
    import main

    certificate = tmp_path / "ca.crt"
    certificate.write_text(
        "-----BEGIN CERTIFICATE-----\\nTEST\\n-----END CERTIFICATE-----\\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "CA_CERTIFICATE_PATH", certificate)

    response = client.get("/security/ca-certificate")

    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('filename="ca.crt"')
    assert response.text == certificate.read_text(encoding="utf-8")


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

    heartbeat_response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "device_id": "11111111-1111-4111-8111-111111111111",
            "mac_address": "AA:BB:CC:DD:EE:10",
            "ip_address": "192.168.1.10",
            "operating_system": "Pardus",
            "agent_version": "1.0.0",
        },
    )

    assert heartbeat_response.status_code == 200
    assert heartbeat_response.json()["durum"] == "connected"
    assert heartbeat_response.json()["device_id"] == "11111111-1111-4111-8111-111111111111"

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
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": "wrong-token"},
        json={
            "device_id": "22222222-2222-4222-8222-222222222222",
            "mac_address": "AA:BB:CC:DD:EE:11",
            "agent_version": "1.0.0",
        },
    )

    assert response.status_code == 401


def test_heartbeat_rejects_unknown_board(client):
    response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": "unknown-token"},
        json={
            "device_id": "33333333-3333-4333-8333-333333333333",
            "mac_address": "AA:BB:CC:DD:EE:99",
            "agent_version": "1.0.0",
        },
    )

    assert response.status_code == 404


def test_heartbeat_rejects_device_uuid_mismatch(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:12",
            "board_name": "UUID Eşleşme Tahtası",
        },
    )

    device_id = created.json()["id"]
    token_response = client.post(
        f"/devices/{device_id}/agent-token"
    )
    agent_token = token_response.json()["agent_token"]

    first_response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "device_id": "44444444-4444-4444-8444-444444444444",
            "mac_address": "AA:BB:CC:DD:EE:12",
            "agent_version": "1.0.0",
        },
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "device_id": "55555555-5555-4555-8555-555555555555",
            "mac_address": "AA:BB:CC:DD:EE:12",
            "agent_version": "1.0.0",
        },
    )

    assert second_response.status_code == 409


def test_heartbeat_rejects_uuid_used_by_another_device(client):
    first = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:13",
            "board_name": "Birinci Tahta",
        },
    )

    second = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:14",
            "board_name": "İkinci Tahta",
        },
    )

    first_token = client.post(
        f"/devices/{first.json()['id']}/agent-token"
    ).json()["agent_token"]

    second_token = client.post(
        f"/devices/{second.json()['id']}/agent-token"
    ).json()["agent_token"]

    shared_uuid = "66666666-6666-4666-8666-666666666666"

    first_response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": first_token},
        json={
            "device_id": shared_uuid,
            "mac_address": "AA:BB:CC:DD:EE:13",
            "agent_version": "1.0.0",
        },
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": second_token},
        json={
            "device_id": shared_uuid,
            "mac_address": "AA:BB:CC:DD:EE:14",
            "agent_version": "1.0.0",
        },
    )

    assert second_response.status_code == 409

def test_network_interfaces_requires_admin_token(client):
    response = client.get(
        "/network/interfaces",
        headers={"Authorization": ""},
    )

    assert response.status_code == 401


def test_network_interfaces(client, monkeypatch):
    monkeypatch.setattr(
        "main.get_local_networks",
        lambda: [
            {
                "interface": "Ethernet",
                "ip_address": "192.168.1.10",
                "network": "192.168.1.0/24",
                "netmask": "255.255.255.0",
            }
        ],
    )

    response = client.get("/network/interfaces")

    assert response.status_code == 200
    assert len(response.json()["networks"]) == 1
    assert response.json()["networks"][0]["network"] == "192.168.1.0/24"


def test_network_scan(client, monkeypatch):
    monkeypatch.setattr(
        "main.scan_local_network",
        lambda network: {
            "network": network,
            "scanned_hosts": 254,
            "found_count": 1,
            "devices": [
                {
                    "ip_address": "192.168.1.20",
                    "mac_address": "AA:BB:CC:DD:EE:20",
                    "responds_to_ping": True,
                }
            ],
        },
    )

    response = client.post(
        "/network/scan",
        json={"network": "192.168.1.0/24"},
    )

    assert response.status_code == 200
    assert response.json()["found_count"] == 1


def test_network_scan_rejects_invalid_network(client, monkeypatch):
    def invalid_scan(network):
        raise ValueError("Yalnızca bu bilgisayarın bağlı olduğu yerel ağ taranabilir.")

    monkeypatch.setattr(
        "main.scan_local_network",
        invalid_scan,
    )

    response = client.post(
        "/network/scan",
        json={"network": "10.0.0.0/24"},
    )

    assert response.status_code == 400


def test_stale_heartbeat_is_offline(client):
    from datetime import datetime, timedelta, timezone
    from models import Device
    with TestingSessionLocal() as db:
        db.add(Device(mac_address='AA:BB:CC:DD:EE:FF', board_name='Test', status='online', last_seen=datetime.now(timezone.utc)-timedelta(minutes=5)))
        db.commit()
    assert client.get('/devices').json()[0]['status'] == 'offline'

def test_agent_configuration_status(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:20",
            "board_name": "Ajan Durum Test Tahtası",
        },
    )

    assert created.status_code == 201
    device_id = created.json()["id"]

    # Anahtar üretilmeden önce ajan yapılandırılmamış olmalı.
    before = client.get("/devices")
    device = before.json()[0]

    assert device["agent_configured"] is False
    assert device["status"] == "offline"

    # Tahtaya özel anahtar üret.
    token_response = client.post(
        f"/devices/{device_id}/agent-token"
    )

    assert token_response.status_code == 200
    agent_token = token_response.json()["agent_token"]

    # Anahtarın özeti API yanıtında açığa çıkmamalı.
    after_token = client.get("/devices")
    device = after_token.json()[0]

    assert device["agent_configured"] is True
    assert "agent_token_hash" not in device
    assert agent_token not in str(device)

    # Ajan bağlantı bildirimi gönder.
    heartbeat = client.post(
        "http://testserver:8001/agent/heartbeat",
        headers={"X-Agent-Token": agent_token},
        json={
            "device_id": "77777777-7777-4777-8777-777777777777",
            "mac_address": "AA:BB:CC:DD:EE:20",
            "ip_address": "192.168.1.20",
            "operating_system": "Pardus",
            "agent_version": "1.4.0",
        },
    )

    assert heartbeat.status_code == 200

    connected = client.get("/devices")
    device = connected.json()[0]

    assert device["agent_configured"] is True
    assert device["status"] == "online"
    assert device["last_seen"] is not None
    assert device["ip_address"] == "192.168.1.20"


def test_agent_configuration_status_without_token(client):
    client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:21",
            "board_name": "Anahtarsız Tahta",
        },
    )

    response = client.get("/devices")

    assert response.status_code == 200

    device = response.json()[0]

    assert device["agent_configured"] is False
    assert device["status"] == "offline"
    assert device["last_seen"] is None

def test_wake_operation_disabled_by_default(client, monkeypatch):

    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:30",
            "board_name": "WoL Güvenlik Testi",
        },
    )

    response = client.post(
        "/operations",
        json={
            "devices": [created.json()["id"]],
            "action": "wake",
        },
    )

    assert response.status_code == 403
    assert "güvenlik nedeniyle kapalı" in response.json()["detail"]


def test_wake_operation_requires_valid_mac(client, monkeypatch):
    from models import Device

    enabled = client.put("/settings/wol", json={"enabled": True})
    assert enabled.status_code == 200

    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:31",
            "board_name": "WoL MAC Testi",
        },
    )

    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(
            id=created.json()["id"]
        ).first()
        device.mac_address = "INVALID-MAC"
        db.commit()

    response = client.post(
        "/operations",
        json={
            "devices": [created.json()["id"]],
            "action": "wake",
        },
    )

    assert response.status_code == 200

    from operations import Operation

    with TestingSessionLocal() as db:
        operation = db.query(Operation).first()
        assert operation.state == "failed"


def test_wake_operation_sends_packet_only_when_enabled(
    client,
    monkeypatch,
):
    from unittest.mock import MagicMock, patch

    enabled = client.put("/settings/wol", json={"enabled": True})
    assert enabled.status_code == 200

    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:32",
            "board_name": "WoL Etkinlik Testi",
        },
    )

    fake_socket = MagicMock()

    with patch(
        "operations.socket.socket"
    ) as socket_factory:
        socket_factory.return_value.__enter__.return_value = fake_socket

        response = client.post(
            "/operations",
            json={
                "devices": [created.json()["id"]],
                "action": "wake",
            },
        )

    assert response.status_code == 200
    fake_socket.setsockopt.assert_called_once()
    fake_socket.sendto.assert_called_once()

    packet, destination = fake_socket.sendto.call_args[0]

    assert len(packet) == 102
    assert destination == ("255.255.255.255", 9)

def _prepare_operation_board(
    client,
    mac,
    operating_system=None,
    last_seen=None,
):
    import uuid
    from datetime import datetime, timezone
    from models import Device

    created = client.post(
        "/devices",
        json={
            "mac_address": mac,
            "board_name": "Güvenlik Test Tahtası",
        },
    )

    assert created.status_code == 201

    board_id = created.json()["id"]

    token_response = client.post(
        f"/devices/{board_id}/agent-token"
    )

    assert token_response.status_code == 200

    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(id=board_id).first()

        device.device_id = str(uuid.uuid4())
        device.operating_system = operating_system
        device.last_seen = last_seen

        db.commit()

    return board_id


def test_shutdown_rejects_unverified_manual_board(client):
    created = client.post(
        "/devices",
        json={
            "mac_address": "AA:BB:CC:DD:EE:A1",
            "board_name": "Doğrulanmamış Tahta",
        },
    )

    response = client.post(
        "/operations",
        json={
            "devices": [created.json()["id"]],
            "action": "shutdown",
        },
    )

    assert response.status_code == 403


def test_shutdown_rejects_windows_device(client):
    from datetime import datetime, timezone

    board_id = _prepare_operation_board(
        client,
        "AA:BB:CC:DD:EE:A2",
        operating_system="Windows",
        last_seen=datetime.now(timezone.utc),
    )

    response = client.post(
        "/operations",
        json={
            "devices": [board_id],
            "action": "shutdown",
        },
    )

    assert response.status_code == 403


def test_shutdown_rejects_stale_pardus_device(client):
    from datetime import datetime, timedelta, timezone

    board_id = _prepare_operation_board(
        client,
        "AA:BB:CC:DD:EE:A3",
        operating_system="Pardus",
        last_seen=datetime.now(timezone.utc) - timedelta(minutes=5),
    )

    response = client.post(
        "/operations",
        json={
            "devices": [board_id],
            "action": "shutdown",
        },
    )

    assert response.status_code == 403


def test_shutdown_accepts_verified_online_pardus_board(client):
    from datetime import datetime, timezone

    board_id = _prepare_operation_board(
        client,
        "AA:BB:CC:DD:EE:A4",
        operating_system="Pardus",
        last_seen=datetime.now(timezone.utc),
    )

    response = client.post(
        "/operations",
        json={
            "devices": [board_id],
            "action": "shutdown",
        },
    )

    assert response.status_code == 200


def test_network_discovery_does_not_register_devices(client, monkeypatch):
    monkeypatch.setattr(
        "main.scan_local_network",
        lambda network: {
            "network": network,
            "scanned_hosts": 254,
            "found_count": 1,
            "devices": [
                {
                    "ip_address": "192.168.1.50",
                    "mac_address": "AA:BB:CC:DD:EE:A5",
                    "responds_to_ping": True,
                }
            ],
        },
    )

    scan = client.post(
        "/network/scan",
        json={"network": "192.168.1.0/24"},
    )

    assert scan.status_code == 200
    assert scan.json()["found_count"] == 1

    registered = client.get("/devices")

    assert registered.status_code == 200
    assert registered.json() == []




def test_agent_api_rejects_non_mtls_listener(client):
    response = client.post(
        "/agent/heartbeat",
        headers={"Host": "testserver:8001"},
        json={
            "device_id": "88888888-8888-4888-8888-888888888888",
            "mac_address": "AA:BB:CC:DD:EE:88",
            "agent_version": "1.12.0",
        },
    )
    assert response.status_code == 426
