from datetime import timedelta

from test_pxe_api import (
    TestingSessionLocal,
    authorize,
    client,
    prepare_valid_board,
    redeem,
)
from imaging import ImageDeployment
from pxe_boot_tickets import PxeBootTicket, ticket_now


def test_successful_redemption_moves_deployment_to_booting(
    client,
    tmp_path,
):
    with TestingSessionLocal() as db:
        _, _, deployment = prepare_valid_board(db, tmp_path)
        deployment_id = deployment.deployment_id

    token = authorize(client).json()["boot_ticket"]
    response = redeem(client, token)

    assert response.json()["authorized"] is True

    with TestingSessionLocal() as db:
        deployment = (
            db.query(ImageDeployment)
            .filter_by(deployment_id=deployment_id)
            .first()
        )

        assert deployment.state == "booting"
        assert deployment.started_at is not None
        assert deployment.updated_at is not None


def test_booting_retry_does_not_reset_started_at(
    client,
    tmp_path,
):
    with TestingSessionLocal() as db:
        _, _, deployment = prepare_valid_board(db, tmp_path)
        deployment_id = deployment.deployment_id

    first_token = authorize(client).json()["boot_ticket"]
    assert redeem(client, first_token).json()["authorized"] is True

    with TestingSessionLocal() as db:
        deployment = (
            db.query(ImageDeployment)
            .filter_by(deployment_id=deployment_id)
            .first()
        )
        original_started_at = deployment.started_at

    second_token = authorize(client).json()["boot_ticket"]
    assert redeem(client, second_token).json()["authorized"] is True

    with TestingSessionLocal() as db:
        deployment = (
            db.query(ImageDeployment)
            .filter_by(deployment_id=deployment_id)
            .first()
        )
        assert deployment.state == "booting"
        assert deployment.started_at == original_started_at


def test_cancelled_deployment_cannot_redeem_ticket(
    client,
    tmp_path,
):
    with TestingSessionLocal() as db:
        _, _, deployment = prepare_valid_board(db, tmp_path)
        deployment_id = deployment.deployment_id

    token = authorize(client).json()["boot_ticket"]

    with TestingSessionLocal() as db:
        deployment = (
            db.query(ImageDeployment)
            .filter_by(deployment_id=deployment_id)
            .first()
        )
        deployment.state = "cancelled"
        db.commit()

    response = redeem(client, token)

    assert response.json()["authorized"] is False
    assert response.json()["reason"] == "deployment_not_found"


def test_old_ticket_records_are_cleaned_on_issue(
    client,
    tmp_path,
):
    old_token_hash = "a" * 64

    with TestingSessionLocal() as db:
        device, image, deployment = prepare_valid_board(db, tmp_path)

        old_time = ticket_now() - timedelta(days=31)

        old_ticket = PxeBootTicket(
            token_hash=old_token_hash,
            device_id=device.id,
            mac_address=device.mac_address,
            deployment_id=deployment.deployment_id,
            image_id=image.image_id,
            created_at=old_time,
            expires_at=old_time + timedelta(minutes=2),
            consumed_at=None,
        )
        db.add(old_ticket)
        db.commit()

    response = authorize(client)
    assert response.json()["authorized"] is True

    with TestingSessionLocal() as db:
        old_ticket = (
            db.query(PxeBootTicket)
            .filter_by(token_hash=old_token_hash)
            .first()
        )
        assert old_ticket is None
