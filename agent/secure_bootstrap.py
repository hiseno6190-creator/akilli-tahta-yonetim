"""Pre-provisioned CA trust and per-board Ed25519 identity bootstrap.

The agent never downloads a trust anchor over an unverified network connection.
"""
import base64
import os
from datetime import datetime, timezone
import subprocess
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.transport import create_ssl_context, open_url


def _write_file(path, data, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def ensure_device_keypair(key_directory, device_id=None):
    """Cihaz kimliği değiştiyse eski anahtarları ve bağlı sertifikayı yeniler."""
    directory = Path(key_directory)
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    private_path = directory / "device.key"
    public_path = directory / "device.pub"
    binding_path = directory / "device.identity"

    if device_id is not None:
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError("Cihaz kimliği anahtar eşleştirmesi için geçersiz.")
        previous_id = binding_path.read_text(encoding="utf-8").strip() if binding_path.is_file() else None
        if previous_id != device_id:
            for stale_name in ("device.key", "device.pub", "device.crt", "device.pem", "device.p12"):
                try:
                    (directory / stale_name).unlink()
                except FileNotFoundError:
                    pass
            _write_file(binding_path, (device_id + "\n").encode("utf-8"), 0o600)

    if private_path.exists():
        private_key = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
        if not isinstance(private_key, Ed25519PrivateKey):
            raise RuntimeError("Tahta özel anahtar dosyasının türü geçersiz.")
    else:
        if public_path.exists():
            raise RuntimeError("Özel anahtar yok ancak açık anahtar var. Güvenlik nedeniyle yeni kimlik üretilmedi.")
        private_key = Ed25519PrivateKey.generate()
        private_bytes = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        _write_file(private_path, private_bytes, 0o600)

    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    public_key = base64.b64encode(public_bytes).decode("ascii")
    if public_path.exists():
        saved_public = public_path.read_text(encoding="ascii").strip()
        if saved_public != public_key:
            raise RuntimeError("Tahta açık anahtarı özel anahtarla eşleşmiyor.")
    else:
        _write_file(public_path, (public_key + "\n").encode("ascii"), 0o600)

    os.chmod(private_path, 0o600)
    os.chmod(public_path, 0o600)
    return {"private_key_path": str(private_path), "public_key": public_key}

def _validate_ca_certificate(pem):
    """Yalnızca önceden güvenilir kanaldan sağlanan geçerli CA sertifikasını kabul eder."""
    try:
        certificate = x509.load_pem_x509_certificate(pem)
    except ValueError as error:
        raise RuntimeError("Önceden yüklenmiş CA sertifikası okunamadı.") from error

    try:
        constraints = certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value
        key_usage = certificate.extensions.get_extension_for_class(
            x509.KeyUsage
        ).value
    except x509.ExtensionNotFound as error:
        raise RuntimeError("Güvenilen sertifika gerekli CA uzantılarını içermiyor.") from error

    if not constraints.ca or not key_usage.key_cert_sign:
        raise RuntimeError("Yüklenen sertifika CA imzalama yetkisine sahip değil.")

    now = datetime.now(timezone.utc)
    not_before = certificate.not_valid_before.replace(tzinfo=timezone.utc)
    not_after = certificate.not_valid_after.replace(tzinfo=timezone.utc)
    if not_before > now or not_after <= now:
        raise RuntimeError("Yüklenen CA sertifikası henüz geçerli değil veya süresi dolmuş.")

    return certificate


def ensure_ca_certificate(server_url, config_directory, existing_ca_path=None):
    """İlk bağlantıda CA indirmez; yalnızca önceden güvenilir biçimde yüklenmiş CA'yı kullanır."""
    if urlparse(server_url).scheme != "https":
        return None

    directory = Path(config_directory) / "certs"
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    certificate_path = directory / "ca.crt"
    pin_path = directory / "ca.sha256"

    source = Path(existing_ca_path).expanduser() if existing_ca_path else None
    if source and source.is_file():
        source_bytes = source.read_bytes()
        if certificate_path.exists():
            if certificate_path.read_bytes() != source_bytes:
                raise RuntimeError(
                    "Kurulum paketi CA sertifikası kayıtlı CA ile farklı. Otomatik güven değişimi reddedildi."
                )
        else:
            _write_file(certificate_path, source_bytes, 0o644)

    if not certificate_path.is_file():
        raise RuntimeError(
            "Güvenilir CA sertifikası bulunamadı. İlk bağlantıda sunucudan CA indirilmez. "
            "Okul sunucusunun açık ca.crt sertifikasını güvenilir kurulum paketine ekleyin."
        )

    pem = certificate_path.read_bytes()
    certificate = _validate_ca_certificate(pem)
    fingerprint = certificate.fingerprint(hashes.SHA256()).hex()

    if pin_path.exists():
        pinned = pin_path.read_text(encoding="ascii").strip()
        if pinned != fingerprint:
            raise RuntimeError(
                "Kayıtlı CA parmak izi değişmiş. Otomatik güven yenilenmedi."
            )
    else:
        _write_file(pin_path, (fingerprint + "\n").encode("ascii"), 0o600)

    verified_context = create_ssl_context(server_url, str(certificate_path))
    health_request = urllib.request.Request(
        server_url + "/health",
        headers={"Cache-Control": "no-cache"},
        method="GET",
    )
    with open_url(health_request, timeout=15, ssl_context=verified_context) as response:
        if response.status != 200:
            raise RuntimeError("Sunucu TLS doğrulama kontrolü başarısız.")

    if os.name != "nt" and os.geteuid() == 0:
        system_ca_dir = Path("/usr/local/share/ca-certificates")
        system_ca_dir.mkdir(parents=True, exist_ok=True)
        system_ca_path = system_ca_dir / "akilli-tahta-local-ca.crt"
        if system_ca_path.resolve() != certificate_path.resolve():
            _write_file(system_ca_path, certificate_path.read_bytes(), 0o644)
        result = subprocess.run(
            ["update-ca-certificates"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                result.stderr.strip()
                or "CA sertifikası Pardus güven deposuna yüklenemedi."
            )

    return str(certificate_path.resolve())
