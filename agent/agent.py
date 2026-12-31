
import argparse
import json
import logging
import os
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request

from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from agent.identity import get_device_identity
from agent.discovery import discover_server
from agent.setup_agent import (
    validate_server_url, agent_api_url,
    client_certificate_needs_renewal, renew_agent_registration,
)
from agent.telemetry import collect, get_operating_system_name
from agent.transport import create_ssl_context, open_url


AGENT_VERSION = "1.12.0"
DEFAULT_INTERVAL = 60
REQUEST_TIMEOUT = 15
MAX_RETRY_INTERVAL = 300
DISCOVERY_INTERVAL_SECONDS = 300
DISCOVERY_TIMEOUT_SECONDS = 12


class IdentityMismatchError(ValueError):
    """Ayar dosyasının bu fiziksel tahtaya ait olmadığını belirtir."""


def get_default_config_path():
    if os.name == "nt":
        base_dir = Path(
            os.getenv("PROGRAMDATA", r"C:\ProgramData")
        )
        return base_dir / "AkilliTahtaAgent" / "config.json"

    return Path("/etc/akilli-tahta-agent/config.json")


def load_config(config_path):
    path = Path(config_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Ayar dosyası bulunamadı: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    if not isinstance(config, dict):
        raise ValueError("Ayar dosyasının içeriği geçersiz.")

    identity = get_device_identity()
    saved_mac = config.get("device_mac_address")

    if (
        not isinstance(saved_mac, str)
        or saved_mac.strip().lower()
        != identity["mac_address"].strip().lower()
    ):
        raise IdentityMismatchError(
            "Ajan ayarları bu tahtaya ait değil. MAC adresi eşleşmedi."
        )

    saved_device_id = config.get("device_id")
    current_device_id = identity["device_id"]

    if saved_device_id is not None:
        if saved_device_id != current_device_id:
            raise IdentityMismatchError(
                "Ajan ayarları bu tahtaya ait değil. "
                "UUID kimliği eşleşmiyor."
            )
    else:
        config["device_id"] = current_device_id

        temporary_path = path.with_name(path.name + ".tmp")

        try:
            with temporary_path.open(
                "x",
                encoding="utf-8",
            ) as file:
                json.dump(config, file, indent=2)
                file.write("\n")

            if os.name != "nt":
                os.chmod(temporary_path, 0o600)

            os.replace(temporary_path, path)

        except Exception:
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise

    server_url = config.get("server_url")
    token = config.get("agent_token")
    interval = config.get(
        "interval_seconds",
        DEFAULT_INTERVAL,
    )
    ca_certificate_path = config.get("ca_certificate_path")

    if not isinstance(server_url, str) or not server_url.strip():
        raise ValueError("Sunucu adresi eksik veya geçersiz.")

    if not isinstance(token, str) or not token.strip():
        raise ValueError("Ajan anahtarı eksik veya geçersiz.")

    if isinstance(interval, bool) or not isinstance(interval, int):
        raise ValueError("Bağlantı aralığı tam sayı olmalıdır.")

    if not 30 <= interval <= 120:
        raise ValueError("Bağlantı aralığı 30–120 saniye olmalıdır.")

    server_url = validate_server_url(server_url)

    client_certificate_path = config.get("client_certificate_path")
    device_private_key_path = config.get("device_private_key_path")
    if urlparse(server_url).scheme == "https":
        if not device_private_key_path or not Path(device_private_key_path).is_file():
            raise ValueError("HTTPS ajan bağlantısı için tahtaya özel özel anahtar zorunludur.")
        if not client_certificate_path:
            client_certificate_path = str(Path(device_private_key_path).with_name("device.crt"))
        if not client_certificate_needs_renewal(client_certificate_path):
            create_ssl_context(
                agent_api_url(server_url), ca_certificate_path,
                client_certificate_path, device_private_key_path,
            )
        elif not ca_certificate_path or not Path(ca_certificate_path).is_file():
            raise ValueError("Süresi dolmuş/eksik istemci sertifikası yenilenemiyor; güvenilir CA sertifikası bulunamadı.")
    else:
        create_ssl_context(server_url, ca_certificate_path)

    return {
        "server_url": server_url,
        "agent_token": token,
        "interval_seconds": interval,
        "device_id": current_device_id,
        "ca_certificate_path": ca_certificate_path,
        "device_private_key_path": device_private_key_path,
        "client_certificate_path": client_certificate_path,
    }


def get_mac_address():
    return get_device_identity()["mac_address"]


def get_local_ip(server_url):
    parsed = urlparse(server_url)

    if not parsed.hostname:
        raise ValueError("Sunucu adresi geçersiz.")

    port = parsed.port or (
        443 if parsed.scheme == "https" else 80
    )

    sock = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM,
    )

    try:
        sock.connect((parsed.hostname, port))
        return sock.getsockname()[0]
    finally:
        sock.close()


def save_discovered_server_url(config_path, server_url):
    """Doğrulanmış yeni sunucu adresini mevcut ajan ayarlarına atomik kaydeder."""
    if not config_path:
        return

    path = Path(config_path)
    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    if not isinstance(config, dict):
        raise ValueError("Ajan ayar dosyası geçersiz; sunucu adresi kaydedilmedi.")

    config["server_url"] = server_url
    temporary_path = path.with_name(path.name + ".discovery.tmp")

    try:
        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(config, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())

        if os.name != "nt":
            os.chmod(temporary_path, 0o600)

        os.replace(temporary_path, path)
    except Exception:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def rediscover_server(
    current_server_url,
    ca_certificate_path,
    config_path=None,
    timeout=DISCOVERY_TIMEOUT_SECONDS,
):
    """Yeni duyuruyu bulur; yalnızca kayıtlı CA ile HTTPS doğrulanırsa adresi değiştirir."""
    discovered_url = discover_server(timeout=timeout)
    if not discovered_url:
        return current_server_url, create_ssl_context(
            current_server_url,
            ca_certificate_path,
        ), False

    discovered_url = validate_server_url(discovered_url)
    ssl_context = create_ssl_context(
        discovered_url,
        ca_certificate_path,
    )

    health_request = urllib.request.Request(
        discovered_url + "/health",
        headers={"Cache-Control": "no-cache"},
        method="GET",
    )
    with open_url(
        health_request,
        timeout=REQUEST_TIMEOUT,
        ssl_context=ssl_context,
    ) as response:
        if response.status != 200:
            raise RuntimeError(
                "Yeni keşfedilen sunucu HTTPS sağlık kontrolünden geçemedi."
            )

    changed = discovered_url != current_server_url
    if changed:
        save_discovered_server_url(config_path, discovered_url)
        logging.info(
            "Yönetim sunucusunun yeni adresi güvenli biçimde doğrulandı: %s",
            discovered_url,
        )

    return discovered_url, ssl_context, changed


def send_heartbeat(server_url, token, ssl_context=None):
    identity = get_device_identity()

    data = {
        "device_id": identity["device_id"],
        "mac_address": identity["mac_address"],
        "ip_address": get_local_ip(server_url),
        "operating_system": get_operating_system_name(),
        "agent_version": AGENT_VERSION,
        "telemetry": collect(),
    }

    body = json.dumps(data).encode("utf-8")

    request = urllib.request.Request(
        server_url + "/agent/heartbeat",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Agent-Token": token,
        },
        method="POST",
    )

    with open_url(
        request,
        timeout=REQUEST_TIMEOUT,
        ssl_context=ssl_context,
    ) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    logging.info(
        "Sunucu bağlantısı başarılı. Tahta: %s",
        result.get("tahta", "Bilinmeyen tahta"),
    )

    return result


def schedule_pxe_restart(operation_id):
    if os.name == "nt":
        command = [
            "shutdown.exe",
            "/r",
            "/t",
            "10",
        ]
    else:
        command = [
            "systemd-run",
            "--quiet",
            "--on-active=10s",
            f"--unit=akilli-tahta-pxe-restart-{operation_id}",
            "/usr/bin/systemctl",
            "reboot",
        ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=REQUEST_TIMEOUT,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip()
            or "PXE sonrası yeniden başlatma planlanamadı."
        )


def poll_operations(
    server_url,
    token,
    device_id,
    ssl_context=None,
):
    if os.getenv("AKILLI_TAHTA_POWER_ENABLED") != "1":
        return

    safe_device_id = quote(str(device_id), safe="")

    base = (
        server_url
        + "/agent/operations/"
        + safe_device_id
    )

    def post(url):
        request = urllib.request.Request(
            url,
            data=b"",
            headers={"X-Agent-Token": token},
            method="POST",
        )

        with open_url(
            request,
            timeout=REQUEST_TIMEOUT,
            ssl_context=ssl_context,
        ) as response:
            content = response.read().decode("utf-8")

        if not content:
            return None

        return json.loads(content)

    order = post(base + "/claim")

    if not order:
        return

    if not isinstance(order, dict):
        logging.warning("Geçersiz komut yanıtı alındı.")
        return

    operation_id = order.get("id")
    action = order.get("action")

    if (
        isinstance(operation_id, bool)
        or not isinstance(operation_id, int)
    ):
        logging.warning("Komut kimliği geçersiz.")
        return

    def report_result(state, message):
        query = urlencode({
            "state": state,
            "message": str(message)[:500],
        })

        return post(
            base
            + f"/{operation_id}/result?"
            + query
        )

    if action in (
        "configure_wol",
        "prepare_pxe",
        "restart_pxe",
    ):
        from agent.boot_config import (
            configure_wol,
            prepare_pxe_boot,
        )

        try:
            if action == "configure_wol":
                result = configure_wol()
            else:
                result = prepare_pxe_boot()

            if not result.get("success"):
                report_result(
                    "failed",
                    result.get("message", "İşlem başarısız."),
                )
                logging.error(
                    "Yönetim işlemi başarısız: %s",
                    result.get("message"),
                )
                return

            if action == "restart_pxe":
                schedule_pxe_restart(operation_id)

                message = (
                    result["message"]
                    + " Yeniden başlatma 10 saniye sonrasına planlandı."
                )
            else:
                message = result["message"]

            report_result("accepted", message)
            logging.info(message)

        except Exception as error:
            logging.exception(
                "Önyükleme yönetim komutu uygulanamadı."
            )

            try:
                report_result(
                    "failed",
                    f"İşlem uygulanamadı: {error}",
                )
            except Exception:
                logging.exception(
                    "İşlem sonucu sunucuya bildirilemedi."
                )

        return

    commands = {
        "shutdown": (
            ["systemctl", "poweroff"]
            if os.name != "nt"
            else ["shutdown.exe", "/s", "/t", "10"]
        ),
        "restart": (
            ["systemctl", "reboot"]
            if os.name != "nt"
            else ["shutdown.exe", "/r", "/t", "10"]
        ),
    }

    command = commands.get(action)

    if command is None:
        report_result(
            "failed",
            f"Desteklenmeyen komut: {action}",
        )
        logging.warning(
            "Desteklenmeyen komut reddedildi: %s",
            action,
        )
        return

    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=(os.name != "nt"),
        )

        report_result(
            "accepted",
            "Yeniden başlatma/kapatma komutu başlatıldı.",
        )

        logging.warning(
            "Uzaktan komut başlatıldı: %s",
            action,
        )

    except (OSError, subprocess.SubprocessError) as error:
        logging.exception(
            "Uzaktan komut çalıştırılamadı."
        )

        report_result(
            "failed",
            f"Komut başlatılamadı: {error}",
        )


def run_agent(config, config_path=None):
    server_url = config["server_url"]
    token = config["agent_token"]
    interval = config["interval_seconds"]
    ca_certificate_path = config.get("ca_certificate_path")
    client_certificate_path = config.get("client_certificate_path")
    device_private_key_path = config.get("device_private_key_path")
    api_url = agent_api_url(server_url)

    def refresh_mtls_context():
        nonlocal api_url, ssl_context
        api_url = agent_api_url(server_url)
        ssl_context = create_ssl_context(
            api_url,
            ca_certificate_path,
            client_certificate_path,
            device_private_key_path,
        )

    def renew_credentials():
        nonlocal token
        if not config_path:
            raise RuntimeError("Sertifika yenilemek için ajan ayar dosyası yolu gerekli.")
        token = renew_agent_registration(
            server_url, ca_certificate_path, config_path
        )
        refresh_mtls_context()

    if client_certificate_needs_renewal(client_certificate_path):
        renew_credentials()
    else:
        ssl_context = create_ssl_context(
            api_url,
            ca_certificate_path,
            client_certificate_path,
            device_private_key_path,
        )

    retry_interval = interval
    next_discovery_at = time.monotonic() + DISCOVERY_INTERVAL_SECONDS
    next_certificate_check = time.monotonic() + 6 * 60 * 60

    logging.info("Akıllı Tahta Ajanı başlatıldı.")
    logging.info("Ajan sürümü: %s", AGENT_VERSION)
    logging.info("Sunucu kayıt adresi: %s", server_url)
    logging.info("mTLS ajan API adresi: %s", api_url)

    while True:
        now = time.monotonic()

        if now >= next_certificate_check:
            try:
                if client_certificate_needs_renewal(client_certificate_path):
                    renew_credentials()
            except Exception:
                logging.exception("İstemci sertifikası otomatik yenilenemedi.")
            next_certificate_check = now + 6 * 60 * 60

        if now >= next_discovery_at:
            try:
                discovered_url, _, changed = rediscover_server(
                    server_url,
                    ca_certificate_path,
                    config_path=config_path,
                )
                if changed:
                    server_url = discovered_url
                    refresh_mtls_context()
                    logging.info("Yeni okul sunucusu adresi mTLS bağlantısı için hazırlandı.")
            except Exception:
                logging.exception(
                    "Periyodik sunucu keşfi başarısız; mevcut doğrulanmış sunucu korunuyor."
                )
            next_discovery_at = time.monotonic() + DISCOVERY_INTERVAL_SECONDS

        try:
            result = send_heartbeat(api_url, token, ssl_context)
            device_id = result.get("device_id")
            if device_id:
                poll_operations(api_url, token, device_id, ssl_context)
            retry_interval = interval

        except urllib.error.HTTPError as error:
            logging.error("mTLS sunucusu HTTP hatası: %s", error.code)
            if error.code in (401, 404) and config_path:
                try:
                    renew_credentials()
                    logging.warning("Ajan token'ı ve mTLS istemci sertifikası yenilendi.")
                    retry_interval = interval
                    time.sleep(retry_interval)
                    continue
                except Exception:
                    logging.exception("Otomatik kimlik/sertifika yenilemesi başarısız oldu.")

            if error.code not in (401, 403, 409):
                try:
                    discovered_url, _, changed = rediscover_server(
                        server_url,
                        ca_certificate_path,
                        config_path=config_path,
                    )
                    if changed:
                        server_url = discovered_url
                        refresh_mtls_context()
                        retry_interval = interval
                except Exception:
                    logging.exception("HTTP hatası sonrası okul sunucusu yeniden keşfedilemedi.")

            retry_interval = min(max(retry_interval * 2, interval), MAX_RETRY_INTERVAL)
            next_discovery_at = time.monotonic() + DISCOVERY_INTERVAL_SECONDS

        except (
            urllib.error.URLError,
            socket.timeout,
            TimeoutError,
            OSError,
            ValueError,
        ) as error:
            logging.error("mTLS okul sunucusu bağlantısı kurulamadı: %s", error)
            reason = getattr(error, "reason", None)
            if config_path and isinstance(reason, ssl.SSLError):
                try:
                    renew_credentials()
                    logging.warning("TLS istemci sertifikası yenilendi; bağlantı yeniden denenecek.")
                    retry_interval = interval
                    time.sleep(retry_interval)
                    continue
                except Exception:
                    logging.exception("mTLS sertifikası yenilenemedi veya sunucu kaydı engellendi.")

            try:
                discovered_url, _, changed = rediscover_server(
                    server_url,
                    ca_certificate_path,
                    config_path=config_path,
                )
                if changed:
                    server_url = discovered_url
                    refresh_mtls_context()
                    retry_interval = interval
            except Exception:
                logging.exception("Bağlantı hatası sonrası okul sunucusu yeniden keşfedilemedi.")

            retry_interval = min(max(retry_interval * 2, interval), MAX_RETRY_INTERVAL)
            next_discovery_at = time.monotonic() + DISCOVERY_INTERVAL_SECONDS

        except Exception:
            logging.exception("Ajan çalışırken beklenmeyen hata oluştu.")
            retry_interval = min(max(retry_interval * 2, interval), MAX_RETRY_INTERVAL)

        time.sleep(retry_interval)



def main():
    parser = argparse.ArgumentParser(
        description="Akıllı Tahta Yönetim Ajanı"
    )

    parser.add_argument(
        "--config",
        default=str(get_default_config_path()),
        help="Ajan ayar dosyasının konumu",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    try:
        from agent.setup_agent import bootstrap_agent_with_retry, prepare_existing_config

        if not Path(args.config).is_file():
            logging.info("İlk açılış algılandı; otomatik sunucu kaydı başlatılıyor.")
            bootstrap_agent_with_retry(config_directory=Path(args.config).parent)
        else:
            try:
                load_config(args.config)
            except IdentityMismatchError:
                logging.warning("MAC/donanım kimliği değişti. Eski kayıt ve cihaz anahtarı yenilenecek.")
                prepare_existing_config(Path(args.config).parent)
                bootstrap_agent_with_retry(config_directory=Path(args.config).parent)

        config = load_config(args.config)

    except (
        OSError,
        ValueError,
        json.JSONDecodeError,
        RuntimeError,
        urllib.error.URLError,
        subprocess.CalledProcessError,
    ) as error:
        logging.error("Otomatik başlangıç/kayıt tamamlanamadı: %s", error)
        raise SystemExit(1) from error

    run_agent(config, config_path=args.config)


if __name__ == "__main__":
    main()
