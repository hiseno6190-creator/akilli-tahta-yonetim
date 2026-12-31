import argparse
import base64
import json
import logging
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.oid import ExtendedKeyUsageOID
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from pathlib import Path
from urllib.parse import urlparse, urlsplit, urlunsplit

from agent.discovery import discover_server
from agent.identity import get_device_identity
from agent.transport import create_ssl_context, open_url
from agent.secure_bootstrap import ensure_ca_certificate, ensure_device_keypair


from datetime import datetime, timedelta, timezone



def agent_api_url(server_url):
    """Ajan trafiğini yalnızca mTLS için ayrılmış 8001/TCP portuna yönlendir."""
    parsed = urlsplit(validate_server_url(server_url))
    host = parsed.hostname
    api_port = 8001
    if ":" in host:
        netloc = f"[{host}]:{api_port}"
    else:
        netloc = f"{host}:{api_port}"
    return urlunsplit((parsed.scheme, netloc, parsed.path.rstrip("/"), "", ""))


def _write_client_certificate(path, certificate_pem):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as file:
            file.write(certificate_pem)
            if not certificate_pem.endswith("\n"):
                file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def validate_issued_client_certificate(
    certificate_pem,
    ca_certificate_path,
    private_key_path,
    device_id,
    expected_serial,
):
    certificate = x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))
    ca_certificate = x509.load_pem_x509_certificate(Path(ca_certificate_path).read_bytes())
    if certificate.issuer != ca_certificate.subject:
        raise RuntimeError("İstemci sertifikasının CA vereni eşleşmiyor.")
    ca_certificate.public_key().verify(
        certificate.signature,
        certificate.tbs_certificate_bytes,
        padding.PKCS1v15(),
        certificate.signature_hash_algorithm,
    )
    private_key = serialization.load_pem_private_key(Path(private_key_path).read_bytes(), password=None)
    if certificate.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    ) != private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    ):
        raise RuntimeError("Sunucunun verdiği sertifika bu tahtanın özel anahtarına ait değil.")
    constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints).value
    if constraints.ca:
        raise RuntimeError("Tahta istemci sertifikası CA yetkisi taşıyamaz.")
    key_usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
    if not key_usage.digital_signature:
        raise RuntimeError("Tahta istemci sertifikası dijital imza yetkisi taşımıyor.")
    eku = certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    if ExtendedKeyUsageOID.CLIENT_AUTH not in eku:
        raise RuntimeError("Sertifika istemci kimlik doğrulama yetkisi taşımıyor.")
    san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    expected_uri = f"urn:akilli-tahta:device:{device_id}"
    if expected_uri not in san.get_values_for_type(x509.UniformResourceIdentifier):
        raise RuntimeError("Sertifika farklı bir tahta kimliğine ait.")
    if format(certificate.serial_number, "x") != expected_serial:
        raise RuntimeError("Sertifika seri numarası sunucu yanıtıyla eşleşmiyor.")
    now = datetime.now(timezone.utc)
    if certificate.not_valid_before.replace(tzinfo=timezone.utc) > now:
        raise RuntimeError("İstemci sertifikası henüz geçerli değil.")
    if certificate.not_valid_after.replace(tzinfo=timezone.utc) <= now:
        raise RuntimeError("İstemci sertifikasının süresi dolmuş.")
    return certificate


def client_certificate_needs_renewal(certificate_path, days=14):
    path = Path(certificate_path or "")
    if not path.is_file():
        return True
    try:
        certificate = x509.load_pem_x509_certificate(path.read_bytes())
        expires = certificate.not_valid_after.replace(tzinfo=timezone.utc)
        return expires <= datetime.now(timezone.utc) + timedelta(days=days)
    except (OSError, ValueError):
        return True

class BootstrapUnavailableError(RuntimeError):
    """İlk açılışta sunucu henüz bulunamadığında kullanılan geçici hata."""


def get_config_directory():
    if os.name == "nt":
        base = Path(os.getenv("PROGRAMDATA", r"C:\ProgramData"))
        return base / "AkilliTahtaAgent"

    return Path("/etc/akilli-tahta-agent")


def validate_server_url(server_url):
    if not isinstance(server_url, str):
        raise ValueError("Sunucu adresi metin olmalıdır.")

    server_url = server_url.strip()
    parsed = urlparse(server_url)

    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Geçerli bir sunucu adresi girilmelidir.")

    if parsed.scheme == "http" and parsed.hostname not in (
        "127.0.0.1",
        "localhost",
        "::1",
    ):
        raise ValueError(
            "Ağ üzerinden bağlantıda HTTPS kullanılmalıdır."
        )

    return server_url.rstrip("/")


def find_ca_certificate():
    """Kurulum paketine veya sistem deposuna eklenmiş okul CA sertifikasını bulur."""
    candidates = [
        os.getenv("AKILLI_TAHTA_CA_CERT"),
        "/etc/akilli-tahta-agent/certs/ca.crt",
        "/usr/local/share/ca-certificates/akilli-tahta-local-ca.crt",
        "/opt/akilli-tahta/certs/ca.crt",
        str(Path.cwd() / "ca.crt"),
        str(Path.cwd() / "certs" / "ca.crt"),
    ]

    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path.resolve())

    return None


def prepare_existing_config(directory=None):
    directory = Path(directory or get_config_directory())
    config_path = directory / "config.json"

    if not config_path.is_file():
        return "missing"

    try:
        with config_path.open("r", encoding="utf-8") as file:
            config = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            "Mevcut ajan ayarı okunamadı. "
            "Güvenlik nedeniyle otomatik silinmedi."
        ) from error

    if not isinstance(config, dict):
        raise RuntimeError(
            "Mevcut ajan ayarı geçersiz. "
            "Güvenlik nedeniyle otomatik silinmedi."
        )

    identity = get_device_identity()

    saved_mac = config.get("device_mac_address")
    saved_device_id = config.get("device_id")

    mac_matches = (
        isinstance(saved_mac, str)
        and saved_mac.strip().lower()
        == identity["mac_address"].strip().lower()
    )

    device_id_matches = (
        saved_device_id is None
        or saved_device_id == identity["device_id"]
    )

    if mac_matches and device_id_matches:
        return "matching"

    config_path.unlink()
    return "removed_stale"


def request_enrollment(
    server_url,
    ca_certificate_path=None,
    public_key=None,
    private_key_path=None,
    client_certificate_path=None,
):
    ssl_context = create_ssl_context(
        server_url,
        ca_certificate_path,
    )

    identity = get_device_identity()
    if not private_key_path or not Path(private_key_path).is_file():
        raise RuntimeError("Cihaza özel imza anahtarı bulunamadı.")

    challenge_request = urllib.request.Request(
        server_url + "/agent/enroll/challenge",
        headers={"Cache-Control": "no-cache"},
        method="GET",
    )
    with open_url(challenge_request, timeout=20, ssl_context=ssl_context) as response:
        challenge_result = json.loads(response.read().decode("utf-8"))
    challenge_id = challenge_result.get("challenge_id")
    if not isinstance(challenge_id, str) or len(challenge_id) < 32:
        raise RuntimeError("Sunucu geçerli kayıt meydan okuması döndürmedi.")

    agent_version = "1.12.0"
    mac_address = identity["mac_address"].upper()
    message = (
        "akilli-tahta-agent-enroll-v1\\n"
        f"{challenge_id}\\n"
        f"{mac_address}\\n"
        f"{identity['device_id']}\\n"
        f"{agent_version}\\n"
        f"{public_key}"
    ).encode("utf-8")
    private_key = serialization.load_pem_private_key(
        Path(private_key_path).read_bytes(), password=None
    )
    if not isinstance(private_key, Ed25519PrivateKey):
        raise RuntimeError("Cihaz imza anahtarı Ed25519 türünde değil.")
    signature = base64.b64encode(private_key.sign(message)).decode("ascii")

    payload = {
        "mac_address": mac_address,
        "device_id": identity["device_id"],
        "agent_version": agent_version,
        "public_key": public_key,
        "challenge_id": challenge_id,
        "signature": signature,
    }

    body = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        server_url + "/agent/enroll",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with open_url(
            request,
            timeout=20,
            ssl_context=ssl_context,
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:
        try:
            details = json.loads(
                error.read().decode("utf-8")
            )
            message = details.get("detail", str(error))
        except Exception:
            message = str(error)

        raise RuntimeError(
            f"Kayıt reddedildi: {message}"
        ) from error

    token = result.get("agent_token")
    certificate_pem = result.get("client_certificate")
    certificate_serial = result.get("client_certificate_serial")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Sunucu geçerli ajan token'ı döndürmedi.")
    if not isinstance(certificate_pem, str) or "BEGIN CERTIFICATE" not in certificate_pem:
        raise RuntimeError("Sunucu CA imzalı istemci sertifikası döndürmedi.")
    if not client_certificate_path:
        raise RuntimeError("İstemci sertifikasının kaydedileceği güvenli dosya yolu belirtilmedi.")
    validate_issued_client_certificate(
        certificate_pem,
        ca_certificate_path,
        private_key_path,
        identity["device_id"],
        certificate_serial,
    )
    _write_client_certificate(client_certificate_path, certificate_pem)
    return token


def create_config(
    directory,
    server_url,
    token,
    interval=60,
    ca_certificate_path=None,
    device_private_key_path=None,
    client_certificate_path=None,
):
    directory = Path(directory)

    if not token or not token.strip():
        raise ValueError("Ajan token'ı boş olamaz.")

    if isinstance(interval, bool) or not isinstance(interval, int):
        raise ValueError("Bağlantı aralığı geçersiz.")

    if not 30 <= interval <= 120:
        raise ValueError(
            "Bağlantı aralığı 30–120 saniye olmalıdır."
        )

    server_url = validate_server_url(server_url)

    if urlparse(server_url).scheme == "https":
        if not ca_certificate_path:
            raise ValueError(
                "HTTPS için CA sertifika yolu zorunludur."
            )

        certificate_path = Path(
            ca_certificate_path
        ).expanduser()

        if not certificate_path.is_file():
            raise FileNotFoundError(
                f"CA sertifikası bulunamadı: {certificate_path}"
            )

        ca_certificate_path = str(certificate_path.resolve())
        if not device_private_key_path or not Path(device_private_key_path).is_file():
            raise ValueError("HTTPS ajan kaydı için tahtaya özel özel anahtar zorunludur.")
        if not client_certificate_path or not Path(client_certificate_path).is_file():
            raise ValueError("HTTPS ajan kaydı için CA imzalı istemci sertifikası zorunludur.")
        client_certificate_path = str(Path(client_certificate_path).resolve())
    else:
        ca_certificate_path = None

    identity = get_device_identity()

    directory.mkdir(parents=True, exist_ok=True)

    if os.name != "nt":
        os.chmod(directory, 0o700)

    config_path = directory / "config.json"

    config = {
        "server_url": server_url,
        "agent_token": token.strip(),
        "interval_seconds": interval,
        "device_mac_address": identity["mac_address"],
        "device_id": identity["device_id"],
        "ca_certificate_path": ca_certificate_path,
        "device_private_key_path": str(device_private_key_path) if device_private_key_path else None,
        "client_certificate_path": str(client_certificate_path) if client_certificate_path else None,
    }

    descriptor = os.open(
        config_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )

    try:
        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
        ) as file:
            json.dump(config, file, indent=2)
            file.write("\n")

    except Exception:
        try:
            config_path.unlink()
        except OSError:
            pass
        raise

    if os.name != "nt":
        os.chmod(config_path, 0o600)

    return config_path


def secure_windows_permissions(directory):
    if os.name != "nt":
        return

    command = [
        "icacls",
        str(directory),
        "/inheritance:r",
        "/grant:r",
        "*S-1-5-18:(OI)(CI)F",
        "*S-1-5-32-544:(OI)(CI)F",
    ]

    subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
    )


def bootstrap_agent(server_url=None, config_directory=None):
    """İlk açılışta sunucuyu bulur ve tahtayı kullanıcı müdahalesi olmadan kaydeder."""
    if os.name != "nt" and os.geteuid() != 0:
        raise RuntimeError("Ajan ilk kaydı yönetici yetkisiyle yapmalıdır.")
    if os.name == "nt":
        raise RuntimeError("Bu otomatik kayıt yalnızca Pardus ajanı içindir.")

    if not server_url:
        server_url = discover_server(timeout=60)
    if not server_url:
        raise BootstrapUnavailableError(
            "Yerel ağda yönetim sunucusu henüz bulunamadı."
        )
    server_url = validate_server_url(server_url)

    config_directory = Path(config_directory or get_config_directory())
    key_directory = Path("/var/lib/akilli-tahta-agent/keys")
    config_directory.mkdir(parents=True, exist_ok=True)
    key_directory.mkdir(parents=True, exist_ok=True)
    os.chmod(config_directory, 0o700)
    os.chmod(key_directory, 0o700)

    ca_certificate_path = ensure_ca_certificate(
        server_url,
        config_directory,
        existing_ca_path=find_ca_certificate(),
    )
    identity = get_device_identity()
    device_keys = ensure_device_keypair(key_directory, device_id=identity["device_id"])

    client_certificate_path = key_directory / "device.crt"
    token = request_enrollment(
        server_url,
        ca_certificate_path=ca_certificate_path,
        public_key=device_keys["public_key"],
        private_key_path=device_keys["private_key_path"],
        client_certificate_path=client_certificate_path,
    )

    config_path = create_config(
        config_directory,
        server_url,
        token,
        ca_certificate_path=ca_certificate_path,
        device_private_key_path=device_keys["private_key_path"],
        client_certificate_path=client_certificate_path,
    )
    return config_path


def bootstrap_agent_with_retry(
    server_url=None,
    config_directory=None,
    initial_retry_seconds=15,
    maximum_retry_seconds=300,
    sleep=None,
):
    """Sunucu/ağ hazır değilse ilk otomatik kaydı süreç içinde yeniden dener."""
    sleep = sleep or time.sleep
    delay = initial_retry_seconds
    while True:
        try:
            return bootstrap_agent(
                server_url=server_url,
                config_directory=config_directory,
            )
        except (
            BootstrapUnavailableError,
            urllib.error.URLError,
            OSError,
            TimeoutError,
            subprocess.CalledProcessError,
        ) as error:
            logging.warning(
                "Otomatik cihaz kaydı henüz tamamlanamadı: %s. %s saniye sonra yeniden denenecek.",
                error,
                delay,
            )
            sleep(delay)
            delay = min(delay * 2, maximum_retry_seconds)


def _public_key_from_private_file(private_key_path):
    path = Path(private_key_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError("Tahtaya ait özel anahtar dosyası bulunamadı.")
    private_key = serialization.load_pem_private_key(
        path.read_bytes(),
        password=None,
    )
    if not isinstance(private_key, Ed25519PrivateKey):
        raise RuntimeError("Tahta özel anahtarı Ed25519 türünde değil.")
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(public_bytes).decode("ascii")


def _save_agent_token(config_path, token):
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)
    if not isinstance(config, dict):
        raise ValueError("Ajan ayar dosyası geçersiz.")
    config["agent_token"] = token
    temporary = path.with_name(path.name + ".token.tmp")
    descriptor = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(config, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def renew_agent_registration(server_url, ca_certificate_path, config_path):
    """Aynı tahtanın anahtarıyla token'ı yeniler veya sunucu kaydını yeniden oluşturur."""
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)
    private_key_path = config.get("device_private_key_path")
    if not private_key_path:
        raise RuntimeError(
            "Bu eski ajan kurulumunda cihaza özel anahtar yolu bulunmuyor; "
            "otomatik kayıt yenilenemedi."
        )
    public_key = _public_key_from_private_file(private_key_path)
    client_certificate_path = config.get("client_certificate_path") or str(Path(private_key_path).with_name("device.crt"))
    token = request_enrollment(
        server_url,
        ca_certificate_path=ca_certificate_path,
        public_key=public_key,
        private_key_path=private_key_path,
        client_certificate_path=client_certificate_path,
    )
    config["client_certificate_path"] = client_certificate_path
    _save_agent_token(path, token)
    return token


def main():
    parser = argparse.ArgumentParser(
        description="Akıllı Tahta otomatik ajan kaydı"
    )
    parser.add_argument(
        "--prepare-install",
        action="store_true",
        help="Mevcut ayarın bu tahtaya ait olduğunu kontrol et.",
    )
    args = parser.parse_args()

    if args.prepare_install:
        try:
            result = prepare_existing_config()
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Güvenlik kontrolü başarısız: {error}")
            return 2
        if result == "matching":
            print("Mevcut ajan ayarı bu tahtaya ait.")
            return 0
        if result == "removed_stale":
            print("Başka tahtaya ait eski ajan ayarı kaldırıldı.")
        else:
            print("İlk açılışta otomatik kayıt yapılacak.")
        return 1

    try:
        print("Yönetim sunucusu otomatik aranıyor...")
        config_path = bootstrap_agent()
        print(f"Otomatik ajan kaydı tamamlandı: {config_path}")
        return 0
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.CalledProcessError,
        urllib.error.URLError,
    ) as error:
        print(f"Otomatik kayıt henüz tamamlanamadı: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
