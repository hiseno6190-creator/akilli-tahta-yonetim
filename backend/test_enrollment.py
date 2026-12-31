from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import uuid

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
    autocommit=False, autoflush=False, bind=TEST_ENGINE
)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

def setup_client():
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    return TestClient(app)

def make_payload(mac, device_id=None, public_key=None):
    return {
        "mac_address": mac,
        "device_id": str(device_id or uuid.uuid4()),
        "agent_version": "1.9.0",
        "public_key": public_key or "A" * 43 + "=",
    }

def test_unknown_board_is_automatically_registered():
    client = setup_client()
    payload = make_payload("AA:BB:CC:DD:EE:71")
    response = client.post("/agent/enroll", json=payload)
    assert response.status_code == 200
    assert response.json()["agent_token"]
    assert response.json()["board_name"] == "Akıllı Tahta DDEE71"
    with TestingSessionLocal() as db:
        device = db.query(Device).filter_by(mac_address=payload["mac_address"]).one()
        assert device.device_id == payload["device_id"]
        assert device.public_key == payload["public_key"]
        assert device.agent_token_hash

def test_existing_board_keeps_name_and_registers_automatically():
    client = setup_client()
    device = Device(mac_address="AA:BB:CC:DD:EE:72", board_name="Fen Laboratuvarı")
    with TestingSessionLocal() as db:
        db.add(device)
        db.commit()
    response = client.post(
        "/agent/enroll",
        json=make_payload("AA:BB:CC:DD:EE:72"),
    )
    assert response.status_code == 200
    assert response.json()["board_name"] == "Fen Laboratuvarı"

def test_same_device_id_cannot_be_registered_to_two_boards():
    client = setup_client()
    shared_id = str(uuid.uuid4())
    first = client.post(
        "/agent/enroll",
        json=make_payload("AA:BB:CC:DD:EE:73", shared_id, "A" * 43 + "="),
    )
    assert first.status_code == 200
    second = client.post(
        "/agent/enroll",
        json=make_payload("AA:BB:CC:DD:EE:74", shared_id, "B" * 43 + "="),
    )
    assert second.status_code == 409

def test_registered_board_rejects_changed_device_key():
    client = setup_client()
    payload = make_payload("AA:BB:CC:DD:EE:75")
    assert client.post("/agent/enroll", json=payload).status_code == 200
    changed = dict(payload)
    changed["public_key"] = "B" * 43 + "="
    assert client.post("/agent/enroll", json=changed).status_code == 409

def test_invalid_mac_is_rejected():
    client = setup_client()
    response = client.post(
        "/agent/enroll",
        json=make_payload("invalid-mac"),
    )
    assert response.status_code == 422

def test_public_key_is_required_and_validated():
    client = setup_client()
    payload = make_payload("AA:BB:CC:DD:EE:76")
    payload.pop("public_key")
    assert client.post("/agent/enroll", json=payload).status_code == 422
    payload = make_payload("AA:BB:CC:DD:EE:77", public_key="invalid")
    assert client.post("/agent/enroll", json=payload).status_code == 422
