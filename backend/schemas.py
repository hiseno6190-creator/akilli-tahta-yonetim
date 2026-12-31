
import re
from uuid import UUID
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class DeviceCreate(BaseModel):
    floor: str | None = Field(default=None, max_length=50)
    classroom: str | None = Field(default=None, max_length=80)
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
    floor: str | None = Field(default=None, max_length=50)
    classroom: str | None = Field(default=None, max_length=80)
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


class DeviceBackupItem(BaseModel):
    mac_address: str
    board_name: str = Field(min_length=1, max_length=100)

    @field_validator("mac_address")
    @classmethod
    def validate_backup_mac(cls, value: str) -> str:
        value = value.strip().upper()
        pattern = r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$"

        if not re.fullmatch(pattern, value):
            raise ValueError("Yedekte geçersiz MAC adresi var.")

        return value

    @field_validator("board_name")
    @classmethod
    def validate_backup_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Yedekte boş tahta adı var.")

        return value


class DeviceBackup(BaseModel):
    backup_version: int = 1
    created_at: datetime
    devices: list[DeviceBackupItem]


class DeviceRestoreResult(BaseModel):
    updated: int
    not_found: int
    message: str



class Telemetry(BaseModel):
    cpu_percent: float = Field(ge=0, le=100)
    ram_percent: float = Field(ge=0, le=100)
    disk_percent: float = Field(ge=0, le=100)
    ram_gib: float = Field(ge=0)
    disk_gib: float = Field(ge=0)
    os_release: str = Field(max_length=200)
    ahenk: str | None = Field(default=None, max_length=40)
    device_type: str | None = Field(default=None, max_length=40)
    device_type_confidence: str | None = Field(default=None, max_length=20)
    device_type_evidence: list[str] = Field(default_factory=list)
    hardware_vendor: str | None = Field(default=None, max_length=120)
    hardware_model: str | None = Field(default=None, max_length=120)
    os_codename: str | None = Field(default=None, max_length=80)

    wol_supported: bool | None = None
    wol_enabled: bool | None = None
    wol_interface: str | None = Field(default=None, max_length=32)
    wol_message: str | None = Field(default=None, max_length=250)

    boot_mode: str | None = Field(default=None, max_length=20)
    secure_boot: bool | None = None
    pxe_available: bool | None = None
    pxe_entries: list[dict] = Field(default_factory=list)
    pxe_bootnext: str | None = Field(default=None, max_length=4)
    pxe_message: str | None = Field(default=None, max_length=250)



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

    floor: str | None = Field(default=None, max_length=50)
    classroom: str | None = Field(default=None, max_length=80)
    telemetry: Telemetry | None = None

    # Anahtarın kendisi değil, yalnızca oluşturulmuş olma durumu
    agent_configured: bool = False
    device_id_configured: bool = False
    public_key_configured: bool = False


class AgentHeartbeat(BaseModel):
    telemetry: Telemetry | None = None
    device_id: UUID
    mac_address: str
    ip_address: str | None = None
    operating_system: str | None = None
    agent_version: str = Field(min_length=1, max_length=30)

    @field_validator("mac_address")
    @classmethod
    def validate_agent_mac(cls, value: str) -> str:
        value = value.strip().upper()
        pattern = r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$"

        if not re.fullmatch(pattern, value):
            raise ValueError("Geçersiz MAC adresi.")

        return value


class NetworkScanRequest(BaseModel):
    network: str = Field(min_length=1, max_length=43)
