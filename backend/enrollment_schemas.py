import base64
import binascii
import re

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class EnrollmentCodeRequest(BaseModel):
    pass


class AgentEnrollmentRequest(BaseModel):
    mac_address: str
    device_id: UUID
    public_key: str = Field(min_length=44, max_length=44)
    enrollment_code: str = Field(min_length=16, max_length=100)
    agent_version: str = Field(min_length=1, max_length=30)

    @field_validator("mac_address")
    @classmethod
    def validate_mac(cls, value: str) -> str:
        value = value.strip().upper()

        if not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", value):
            raise ValueError("Geçersiz MAC adresi.")

        return value

    @field_validator("public_key")
    @classmethod
    def validate_public_key(cls, value: str) -> str:
        try:
            decoded = base64.b64decode(
                value,
                validate=True,
            )
        except (ValueError, binascii.Error) as error:
            raise ValueError(
                "Açık anahtar geçerli Base64 biçiminde değil."
            ) from error

        if len(decoded) != 32:
            raise ValueError(
                "Ed25519 açık anahtarı 32 bayt olmalıdır."
            )

        # Kanonik Base64 gösterimini zorunlu tut.
        if base64.b64encode(decoded).decode("ascii") != value:
            raise ValueError("Açık anahtar biçimi geçersiz.")

        return value


class AgentEnrollmentResponse(BaseModel):
    device_id: str
    board_name: str
    agent_token: str
    message: str
