import re
import base64

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class EnrollmentCodeRequest(BaseModel):
    pass


class AgentEnrollmentRequest(BaseModel):
    mac_address: str
    device_id: UUID
    agent_version: str = Field(min_length=1, max_length=30)
    public_key: str = Field(min_length=44, max_length=44)
    challenge_id: str = Field(min_length=32, max_length=64)
    signature: str = Field(min_length=80, max_length=100)

    @field_validator("public_key")
    @classmethod
    def validate_public_key(cls, value: str) -> str:
        try:
            decoded = base64.b64decode(value, validate=True)
        except (ValueError, TypeError):
            raise ValueError("Geçersiz Ed25519 açık anahtarı.")
        if len(decoded) != 32:
            raise ValueError("Ed25519 açık anahtarı 32 bayt olmalıdır.")
        return value

    @field_validator("signature")
    @classmethod
    def validate_signature(cls, value: str) -> str:
        try:
            raw = base64.b64decode(value, validate=True)
        except (ValueError, TypeError):
            raise ValueError("Geçersiz Ed25519 imzası.")
        if len(raw) != 64:
            raise ValueError("Ed25519 imzası 64 bayt olmalıdır.")
        return value

    @field_validator("mac_address")
    @classmethod
    def validate_mac(cls, value: str) -> str:
        value = value.strip().upper()

        if not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", value):
            raise ValueError("Geçersiz MAC adresi.")

        return value


class AgentEnrollmentResponse(BaseModel):
    device_id: str
    board_name: str
    agent_token: str
    message: str
