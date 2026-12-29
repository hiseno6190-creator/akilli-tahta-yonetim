
import platform
import shutil
import subprocess
from pathlib import Path

from agent.boot_config import collect_boot_status


def get_operating_system_name():
    """Yalnızca Pardus işletim sistemini desteklenen sistem olarak tanı."""
    if platform.system() != "Linux":
        return "Desteklenmiyor"

    try:
        release = platform.freedesktop_os_release()
    except (OSError, AttributeError):
        return "Desteklenmiyor"

    # ID alanı tam olarak pardus olmalı.
    # ID_LIKE veya PRETTY_NAME üzerinden tahmin yapılmaz.
    operating_system_id = (
        release.get("ID", "").strip().lower()
    )

    if operating_system_id == "pardus":
        return "Pardus"

    return "Desteklenmiyor"


def collect():
    """Tahtanın donanım ve işletim sistemi bilgilerini topla."""
    import psutil

    cpu_percent = psutil.cpu_percent(interval=0.2)
    memory = psutil.virtual_memory()

    disk_path = Path.home().anchor or "/"
    disk = psutil.disk_usage(disk_path)

    result = {
        "cpu_percent": round(cpu_percent, 1),
        "ram_percent": round(memory.percent, 1),
        "disk_percent": round(disk.percent, 1),
        "ram_gib": round(memory.total / (1024 ** 3), 2),
        "disk_gib": round(disk.total / (1024 ** 3), 2),
        "os_release": platform.release(),
        "operating_system": get_operating_system_name(),
    }

    if platform.system() == "Linux":
        try:
            release = platform.freedesktop_os_release()
            result["os_release"] = release.get(
                "PRETTY_NAME",
                platform.release(),
            )
        except (OSError, AttributeError):
            pass

        if shutil.which("systemctl"):
            try:
                process = subprocess.run(
                    [
                        "systemctl",
                        "is-active",
                        "ahenk.service",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )

                result["ahenk"] = (
                    process.stdout.strip()[:40] or "unknown"
                )

            except (
                OSError,
                subprocess.TimeoutExpired,
            ):
                result["ahenk"] = "unknown"

    # WoL ve PXE bilgileri Ahenk kontrolünden bağımsız toplanır.
    try:
        result.update(collect_boot_status())
    except Exception:
        result.update({
            "wol_supported": None,
            "wol_enabled": None,
            "wol_interface": None,
            "wol_message": "WoL bilgisi alınamadı.",
            "boot_mode": None,
            "secure_boot": None,
            "pxe_available": None,
            "pxe_entries": [],
            "pxe_bootnext": None,
            "pxe_message": "PXE bilgisi alınamadı.",
        })

    return result
