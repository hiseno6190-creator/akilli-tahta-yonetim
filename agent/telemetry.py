import platform
import shutil
import subprocess
from pathlib import Path

from agent.boot_config import collect_boot_status


ETAP_PACKAGE_MARKERS = (
    "eta-cinnamon-desktop",
    "eta-keyboard",
    "eta-info",
)


def _read_dmi_value(name):
    """Read a bounded SMBIOS/DMI value without executing shell commands."""
    path = Path("/sys/class/dmi/id") / name
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None

    value = " ".join(value.split())
    if not value or value.lower() in ("none", "unknown", "not specified"):
        return None
    return value[:120]


def _installed_etap_packages():
    """Return only known ETAP marker packages that are actually installed."""
    executable = shutil.which("dpkg-query")
    if not executable:
        return []

    installed = []
    for package in ETAP_PACKAGE_MARKERS:
        try:
            result = subprocess.run(
                [
                    executable,
                    "-W",
                    "-f=${{db:Status-Status}}",
                    package,
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue

        if result.returncode == 0 and result.stdout.strip() == "installed":
            installed.append(package)

    return installed


def get_device_type_info(release=None):
    """Classify ETAP smartboards conservatively; never infer from touch alone."""
    if platform.system() != "Linux":
        return {
            "device_type": "unsupported",
            "device_type_confidence": "low",
            "device_type_evidence": ["linux olmayan işletim sistemi"],
            "hardware_vendor": None,
            "hardware_model": None,
            "os_codename": None,
        }

    if release is None:
        try:
            release = platform.freedesktop_os_release()
        except (OSError, AttributeError):
            release = {}

    os_id = str(release.get("ID", "")).strip().lower()
    codename = str(release.get("VERSION_CODENAME", "")).strip().lower()
    vendor = _read_dmi_value("sys_vendor")
    model = _read_dmi_value("product_name")

    if os_id != "pardus":
        return {
            "device_type": "unsupported",
            "device_type_confidence": "low",
            "device_type_evidence": ["Pardus işletim sistemi doğrulanmadı"],
            "hardware_vendor": vendor,
            "hardware_model": model,
            "os_codename": codename or None,
        }

    evidence = []
    packages = _installed_etap_packages()

    if codename.startswith("etap-"):
        evidence.append("Pardus ETAP sürüm kodu")
    if packages:
        evidence.extend("ETAP paketi: " + package for package in packages)

    # DMI vendor/model are useful context, but are deliberately not proof.
    if vendor:
        evidence.append("SMBIOS üreticisi mevcut")
    if model:
        evidence.append("SMBIOS modeli mevcut")

    strong_etap_evidence = codename.startswith("etap-") or len(packages) >= 2

    if strong_etap_evidence:
        device_type = "etap_smartboard"
        confidence = "high"
    else:
        device_type = "pardus_unclassified"
        confidence = "low"
        evidence.insert(0, "ETAP için yeterli işletim sistemi/paket kanıtı yok")

    return {
        "device_type": device_type,
        "device_type_confidence": confidence,
        "device_type_evidence": evidence[:8],
        "hardware_vendor": vendor,
        "hardware_model": model,
        "os_codename": codename or None,
    }


def get_operating_system_name():
    """Yalnızca Pardus işletim sistemini desteklenen sistem olarak tanı."""
    if platform.system() != "Linux":
        return "Desteklenmiyor"

    try:
        release = platform.freedesktop_os_release()
    except (OSError, AttributeError):
        return "Desteklenmiyor"

    operating_system_id = release.get("ID", "").strip().lower()
    if operating_system_id == "pardus":
        return "Pardus"

    return "Desteklenmiyor"


def collect():
    """Tahtanın donanım, işletim sistemi ve önyükleme bilgilerini topla."""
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
            result.update(get_device_type_info(release))
        except (OSError, AttributeError):
            result.update(get_device_type_info({}))

        if shutil.which("systemctl"):
            try:
                process = subprocess.run(
                    ["systemctl", "is-active", "ahenk.service"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                result["ahenk"] = process.stdout.strip()[:40] or "unknown"
            except (OSError, subprocess.TimeoutExpired):
                result["ahenk"] = "unknown"
    else:
        result.update(get_device_type_info({}))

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
