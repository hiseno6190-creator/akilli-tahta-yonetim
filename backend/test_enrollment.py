from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import uuid
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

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

def make_payload(mac, device_id=None, public_key=None, private_key=None, challenge_id="0123456789abcdef0123456789abcdef"):
    private_key = private_key or Ed25519PrivateKey.generate()
    device_id = str(device_id or uuid.uuid4())
    if public_key is None:
        public_key = base64.b64encode(private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )).decode("ascii")
    message = (
        "akilli-tahta-agent-enroll-v1\\n"
        f"{challenge_id}\\n"
        f"{mac.upper()}\\n"
        f"{device_id}\\n"
        "1.11.0\\n"
        f"{public_key}"
    ).encode("utf-8")
    return {
        "mac_address": mac, "device_id": device_id,
        "agent_version": "1.11.0", "public_key": public_key,
        "challenge_id": challenge_id,
        "signature": base64.b64encode(private_key.sign(message)).decode("ascii"),
    }, private_key

def test_unknown_board_is_automatically_registered():
    client = setup_client()
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    payload, _ = make_payload("AA:BB:CC:DD:EE:71", challenge_id=challenge_id)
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
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    payload, _ = make_payload("AA:BB:CC:DD:EE:72", challenge_id=challenge_id)
    response = client.post("/agent/enroll", json=payload)
    assert response.status_code == 200
    assert response.json()["board_name"] == "Fen Laboratuvarı"

def test_same_device_id_cannot_be_registered_to_two_boards():
    client = setup_client()
    shared_id = str(uuid.uuid4())
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    first_payload, _ = make_payload("AA:BB:CC:DD:EE:73", shared_id, challenge_id=challenge_id)
    first = client.post("/agent/enroll", json=first_payload)
    assert first.status_code == 200
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    second_payload, _ = make_payload("AA:BB:CC:DD:EE:74", shared_id, challenge_id=challenge_id)
    second = client.post("/agent/enroll", json=second_payload)
    assert second.status_code == 409

def test_registered_board_rejects_changed_device_key():
    client = setup_client()
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    payload, _ = make_payload("AA:BB:CC:DD:EE:75", challenge_id=challenge_id)
    assert client.post("/agent/enroll", json=payload).status_code == 200
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    changed, _ = make_payload("AA:BB:CC:DD:EE:75", device_id=payload["device_id"], challenge_id=challenge_id)
    assert client.post("/agent/enroll", json=changed).status_code == 409

def test_invalid_mac_is_rejected():
    client = setup_client()
    response = client.post(
        "/agent/enroll",
        json=make_payload("invalid-mac")[0],
    )
    assert response.status_code == 422

def test_public_key_is_required_and_validated():
    client = setup_client()
    payload, _ = make_payload("AA:BB:CC:DD:EE:76")
    payload.pop("public_key")
    assert client.post("/agent/enroll", json=payload).status_code == 422
    payload = make_payload("AA:BB:CC:DD:EE:77", public_key="invalid")[0]
    assert client.post("/agent/enroll", json=payload).status_code == 422


def test_enrollment_rejects_replayed_challenge():
    client = setup_client()
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    payload, _ = make_payload("AA:BB:CC:DD:EE:78", challenge_id=challenge_id)
    assert client.post("/agent/enroll", json=payload).status_code == 200
    assert client.post("/agent/enroll", json=payload).status_code == 401


def test_enrollment_rejects_invalid_signature():
    client = setup_client()
    challenge_id = client.get("/agent/enroll/challenge").json()["challenge_id"]
    payload, _ = make_payload("AA:BB:CC:DD:EE:79", challenge_id=challenge_id)
    payload["signature"] = base64.b64encode(b"X" * 64).decode("ascii")
    assert client.post("/agent/enroll", json=payload).status_code == 401
