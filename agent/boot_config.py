import json
import os
import re
import subprocess
import sys

from pathlib import Path

from agent.identity import get_device_identity


WOL_CONFIG = Path("/etc/akilli-tahta-agent/wol.json")
WOL_SERVICE = "akilli-tahta-wol.service"


def run_command(command, timeout=15):
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return result.returncode, result.stdout, result.stderr

    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, "", str(error)


def find_interface_by_mac(mac_address):
    root = Path("/sys/class/net")
    target_mac = mac_address.strip().lower()

    if not root.exists():
        return None

    for interface in root.iterdir():
        if interface.name == "lo":
            continue

        if not (interface / "device").exists():
            continue

        try:
            current_mac = (
                interface / "address"
            ).read_text(encoding="utf-8").strip().lower()

            if current_mac == target_mac:
                return interface.name

        except OSError:
            continue

    return None


def find_ethernet_interface():
    identity = get_device_identity()

    return find_interface_by_mac(
        identity["mac_address"]
    )


def inspect_wol():
    interface = find_ethernet_interface()

    if not interface:
        return {
            "wol_supported": None,
            "wol_enabled": None,
            "wol_interface": None,
            "wol_message": "Fiziksel Ethernet arayüzü bulunamadı.",
        }

    code, output, error = run_command(
        ["ethtool", interface]
    )

    if code != 0:
        return {
            "wol_supported": None,
            "wol_enabled": None,
            "wol_interface": interface,
            "wol_message": error or "WoL bilgisi okunamadı.",
        }

    supported = re.search(
        r"Supports Wake-on:\s*(\S+)",
        output,
    )

    current = re.search(
        r"Wake-on:\s*(\S+)",
        output,
    )

    supported_modes = supported.group(1) if supported else ""
    current_mode = current.group(1) if current else ""

    return {
        "wol_supported": "g" in supported_modes,
        "wol_enabled": current_mode == "g",
        "wol_interface": interface,
        "wol_message": "WoL bilgisi kontrol edildi.",
    }


def inspect_pxe():
    efi_path = Path("/sys/firmware/efi")

    if not efi_path.exists():
        return {
            "boot_mode": "Legacy",
            "secure_boot": None,
            "pxe_available": False,
            "pxe_entries": [],
            "pxe_bootnext": None,
            "pxe_message": "UEFI bulunamadı. Fiziksel kontrol gerekebilir.",
        }

    code, output, error = run_command(
        ["efibootmgr", "-v"]
    )

    if code != 0:
        return {
            "boot_mode": "UEFI",
            "secure_boot": None,
            "pxe_available": False,
            "pxe_entries": [],
            "pxe_bootnext": None,
            "pxe_message": error or "UEFI açılış bilgileri okunamadı.",
        }

    entries = []

    for line in output.splitlines():
        match = re.match(
            r"^Boot([0-9A-Fa-f]{4})\*?\s+(.+)$",
            line.strip(),
        )

        if not match:
            continue

        number, description = match.groups()

        if re.search(
            r"pxe|network|ipv4|ipv6|ethernet|lan",
            description,
            re.IGNORECASE,
        ):
            entries.append({
                "number": number.upper(),
                "description": description[:120],
            })

    bootnext_match = re.search(
        r"^BootNext:\s*([0-9A-Fa-f]{4})",
        output,
        re.MULTILINE,
    )

    secure_boot = None

    mok_code, mok_output, _ = run_command(
        ["mokutil", "--sb-state"]
    )

    if mok_code == 0:
        if "enabled" in mok_output.lower():
            secure_boot = True
        elif "disabled" in mok_output.lower():
            secure_boot = False

    return {
        "boot_mode": "UEFI",
        "secure_boot": secure_boot,
        "pxe_available": bool(entries),
        "pxe_entries": entries,
        "pxe_bootnext": (
            bootnext_match.group(1).upper()
            if bootnext_match else None
        ),
        "pxe_message": (
            "UEFI ağ açılış kaydı bulundu."
            if entries
            else "UEFI ağ açılış kaydı bulunamadı."
        ),
    }


def apply_persistent_wol():
    """Açılışta daha önce kaydedilmiş WoL ayarını uygula."""
    if os.name != "posix" or os.geteuid() != 0:
        return False

    try:
        config = json.loads(
            WOL_CONFIG.read_text(encoding="utf-8")
        )

        mac_address = config["mac_address"]

    except (OSError, ValueError, KeyError, TypeError):
        return False

    interface = find_interface_by_mac(mac_address)

    if not interface:
        return False

    code, _, _ = run_command(
        ["ethtool", "-s", interface, "wol", "g"]
    )

    if code != 0:
        return False

    return True


def configure_wol():
    """WoL ayarını etkinleştir ve kalıcı hâle getir."""
    if os.name != "posix" or os.geteuid() != 0:
        return {
            "success": False,
            "message": "WoL ayarı için Linux yönetici yetkisi gerekli.",
        }

    identity = get_device_identity()
    mac_address = identity["mac_address"]

    before = inspect_wol()

    if before["wol_supported"] is not True:
        return {
            "success": False,
            "message": "Ağ kartı Magic Packet WoL desteği bildirmiyor.",
        }

    interface = before["wol_interface"]

    code, _, error = run_command(
        ["ethtool", "-s", interface, "wol", "g"]
    )

    if code != 0:
        return {
            "success": False,
            "message": error or "WoL etkinleştirilemedi.",
        }

    try:
        WOL_CONFIG.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary_path = WOL_CONFIG.with_suffix(".tmp")

        temporary_path.write_text(
            json.dumps({
                "mac_address": mac_address,
            }, indent=2),
            encoding="utf-8",
        )

        os.chmod(temporary_path, 0o600)
        temporary_path.replace(WOL_CONFIG)
        os.chmod(WOL_CONFIG, 0o600)

    except OSError as error:
        return {
            "success": False,
            "message": f"Kalıcı WoL ayarı kaydedilemedi: {error}",
        }

    code, _, error = run_command(
        ["systemctl", "daemon-reload"]
    )

    if code != 0:
        return {
            "success": False,
            "message": error or "systemd yeniden yüklenemedi.",
        }

    code, _, error = run_command(
        ["systemctl", "enable", "--now", WOL_SERVICE]
    )

    if code != 0:
        return {
            "success": False,
            "message": (
                error
                or "Kalıcı WoL servisi etkinleştirilemedi."
            ),
        }

    after = inspect_wol()

    if after["wol_enabled"] is not True:
        return {
            "success": False,
            "message": "WoL ayarı yeniden kontrolde doğrulanamadı.",
        }

    return {
        "success": True,
        "message": (
            "WoL etkinleştirildi, kalıcı ayar kaydedildi "
            "ve yeniden kontrol edildi."
        ),
    }


def prepare_pxe_boot():
    """Bir sonraki açılışı UEFI PXE olarak ayarla."""
    if os.name != "posix" or os.geteuid() != 0:
        return {
            "success": False,
            "message": "PXE ayarı için Linux yönetici yetkisi gerekli.",
        }

    status = inspect_pxe()

    if status["boot_mode"] != "UEFI":
        return {
            "success": False,
            "message": "UEFI bulunamadı. PXE ayarı fiziksel kontrol gerektiriyor.",
        }

    if not status["pxe_entries"]:
        return {
            "success": False,
            "message": "UEFI içinde tanınan PXE açılış kaydı bulunamadı.",
        }

    entry = status["pxe_entries"][0]["number"]

    code, _, error = run_command(
        ["efibootmgr", "-n", entry]
    )

    if code != 0:
        return {
            "success": False,
            "message": error or "PXE açılış sırası ayarlanamadı.",
        }

    after = inspect_pxe()

    if after["pxe_bootnext"] != entry:
        return {
            "success": False,
            "message": "PXE ayarı yazıldı ancak doğrulanamadı.",
        }

    return {
        "success": True,
        "message": (
            "Bir sonraki açılış PXE olarak ayarlandı. "
            "Tahta henüz yeniden başlatılmadı."
        ),
    }


def collect_boot_status():
    result = {}

    try:
        result.update(inspect_wol())
    except Exception:
        result.update({
            "wol_supported": None,
            "wol_enabled": None,
            "wol_interface": None,
            "wol_message": "WoL bilgisi okunamadı.",
        })

    try:
        result.update(inspect_pxe())
    except Exception:
        result.update({
            "boot_mode": None,
            "secure_boot": None,
            "pxe_available": None,
            "pxe_entries": [],
            "pxe_bootnext": None,
            "pxe_message": "PXE bilgisi okunamadı.",
        })

    return result


if __name__ == "__main__":
    if "--apply-persistent-wol" in sys.argv:
        sys.exit(0 if apply_persistent_wol() else 1)
