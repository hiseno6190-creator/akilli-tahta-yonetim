import re

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class EnrollmentCodeRequest(BaseModel):
    pass


class AgentEnrollmentRequest(BaseModel):
    mac_address: str
    device_id: UUID
    enrollment_code: str = Field(min_length=16, max_length=100)
    agent_version: str = Field(min_length=1, max_length=30)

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
