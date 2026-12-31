from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pxe_policy import (
    evaluate_pxe_authorization,
    normalize_mac,
)


MAC = "AA:BB:CC:DD:EE:01"


def create_device(**overrides):
    values = {
        "id": 10,
        "mac_address": MAC,
        "device_id": "device-uuid-001",
        "agent_token_hash": "hashed-agent-token",
        "operating_system": "Pardus",
        "last_seen": datetime.now(timezone.utc),
        "agent_version": "1.7.0",
        "public_key": None,
    }
    values.update(overrides)

    return SimpleNamespace(**values)


def create_deployment(**overrides):
    values = {
        "deployment_id": "deployment-001",
        "image_id": "image-001",
        "device_id": 10,
        "mac_address": MAC,
        "state": "authorized",
    }
    values.update(overrides)

    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("aa:bb:cc:dd:ee:01", MAC),
        ("aa-bb-cc-dd-ee-01", MAC),
        ("invalid", None),
        ("00:00:00:00:00:00", None),
        ("FF:FF:FF:FF:FF:FF", None),
        ("01:00:00:00:00:01", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_mac(value, expected):
    assert normalize_mac(value) == expected


def test_authorizes_verified_registered_board():
    result = evaluate_pxe_authorization(
        create_device(),
        create_deployment(),
        MAC,
    )

    assert result.allowed is True
    assert result.reason == "authorized"
    assert result.deployment_id == "deployment-001"
    assert result.image_id == "image-001"


def test_rejects_unknown_board():
    result = evaluate_pxe_authorization(
        None,
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "device_not_registered"


def test_rejects_mac_mismatch():
    result = evaluate_pxe_authorization(
        create_device(),
        create_deployment(),
        "AA:BB:CC:DD:EE:02",
    )

    assert result.allowed is False
    assert result.reason == "mac_mismatch"


def test_rejects_missing_agent_identity():
    result = evaluate_pxe_authorization(
        create_device(agent_token_hash=None),
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "partial_agent_identity"


def test_rejects_unverified_board():
    result = evaluate_pxe_authorization(
        create_device(last_seen=None),
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "device_not_verified"


def test_rejects_non_pardus_board():
    result = evaluate_pxe_authorization(
        create_device(operating_system="Windows"),
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "unsupported_operating_system"


@pytest.mark.parametrize(
    "state",
    [
        "imaging",
        "verifying",
        "completed",
        "failed",
        "cancelled",
    ],
)
def test_rejects_inactive_deployment(state):
    result = evaluate_pxe_authorization(
        create_device(),
        create_deployment(state=state),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "deployment_not_active"


def test_allows_booting_deployment_retry():
    result = evaluate_pxe_authorization(
        create_device(),
        create_deployment(state="booting"),
        MAC,
    )

    assert result.allowed is True


def test_rejects_deployment_for_another_device():
    result = evaluate_pxe_authorization(
        create_device(),
        create_deployment(device_id=99),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "device_mismatch"

def test_authorizes_registered_agentless_board_for_initial_imaging():
    result = evaluate_pxe_authorization(
        create_device(
            device_id=None,
            agent_token_hash=None,
            operating_system=None,
            last_seen=None,
            agent_version=None,
            public_key=None,
        ),
        create_deployment(),
        MAC,
    )

    assert result.allowed is True
    assert result.reason == "authorized_agentless_initial_imaging"


@pytest.mark.parametrize(
    "identity",
    [
        {"device_id": "device-uuid-001", "agent_token_hash": None},
        {"device_id": None, "agent_token_hash": "hashed-agent-token"},
    ],
)
def test_rejects_partial_agent_identity(identity):
    values = {
        "device_id": None,
        "agent_token_hash": None,
        "operating_system": None,
        "last_seen": None,
        "agent_version": None,
        "public_key": None,
    }
    values.update(identity)

    result = evaluate_pxe_authorization(
        create_device(**values),
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "partial_agent_identity"


def test_rejects_offline_agented_board():
    result = evaluate_pxe_authorization(
        create_device(
            last_seen=datetime.now(timezone.utc).replace(
                year=datetime.now(timezone.utc).year - 1
            )
        ),
        create_deployment(),
        MAC,
    )

    assert result.allowed is False
    assert result.reason == "device_not_online_or_verified"
