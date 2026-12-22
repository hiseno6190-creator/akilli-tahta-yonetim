
import re
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class DeviceCreate(BaseModel):
    mac_address: str
    board_name: str = Field(min_length=1, max_length=100)
    ip_address: str | None = None
    operating_system: str | None = None
    agent_version: str | None = None

    @field_validator("mac_address")
    @classmethod
    def validate_mac_address(cls, value: str) -> str:
        value = value.strip().upper()

        pattern = r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$"

        if not re.fullmatch(pattern, value):
            raise ValueError("Geçersiz MAC adresi.")

        return value


class DeviceUpdate(BaseModel):
    board_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    ip_address: str | None = None
    operating_system: str | None = None
    agent_version: str | None = None

    @field_validator("board_name")
    @classmethod
    def validate_board_name(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()

            if not value:
                raise ValueError("Tahta adı boş bırakılamaz.")

        return value


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    mac_address: str
    board_name: str
    ip_address: str | None
    operating_system: str | None
    agent_version: str | None
    status: str
    registered_at: datetime
    last_seen: datetime | None
