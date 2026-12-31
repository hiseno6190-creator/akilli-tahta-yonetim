"""CA-backed mTLS certificates for individual smart-board agents."""

import base64
import ssl
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID


def _load_ca(directory):
    directory = Path(directory)
    cert_path = directory / "ca.crt"
    key_path = directory / "ca.key"
    if not cert_path.is_file() or not key_path.is_file():
        raise RuntimeError("Sunucu CA sertifikası veya imzalama anahtarı bulunamadı.")
    certificate = x509.load_pem_x509_certificate(cert_path.read_bytes())
    private_key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if certificate.public_key().public_numbers() != private_key.public_key().public_numbers():
        raise RuntimeError("Sunucu CA özel anahtarı ve sertifikası eşleşmiyor.")
    try:
        constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints).value
        key_usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
    except x509.ExtensionNotFound as error:
        raise RuntimeError("Sunucu CA sertifikasında zorunlu CA uzantıları bulunmuyor.") from error
    now = datetime.now(timezone.utc)
    if not constraints.ca or not key_usage.key_cert_sign:
        raise RuntimeError("Sunucu sertifikası CA imzalama yetkisine sahip değil.")
    if certificate.not_valid_before.replace(tzinfo=timezone.utc) > now or certificate.not_valid_after.replace(tzinfo=timezone.utc) <= now:
        raise RuntimeError("Sunucu CA sertifikası geçerli değil veya süresi dolmuş.")
    return certificate, private_key


def issue_device_certificate(directory, device_id, public_key_b64, validity_days=90):
    ca_certificate, ca_key = _load_ca(directory)
    try:
        raw_public_key = base64.b64decode(public_key_b64, validate=True)
        device_public_key = ed25519.Ed25519PublicKey.from_public_bytes(raw_public_key)
    except (ValueError, TypeError) as error:
        raise ValueError("Tahta açık anahtarı geçersiz.") from error

    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"AkilliTahta-{device_id}")]))
        .issuer_name(ca_certificate.subject)
        .public_key(device_public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(days=validity_days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False,
                key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False,
                encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([
                x509.UniformResourceIdentifier(f"urn:akilli-tahta:device:{device_id}")
            ]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    pem = certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")
    return {
        "certificate": pem,
        "serial": format(certificate.serial_number, "x"),
        "expires_at": certificate.not_valid_after.replace(tzinfo=timezone.utc).isoformat(),
    }


def write_certificate_revocation_list(directory, revoked_rows):
    ca_certificate, ca_key = _load_ca(directory)
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca_certificate.subject)
        .last_update(now - timedelta(minutes=2))
        .next_update(now + timedelta(days=365))
    )
    for serial, revoked_at in revoked_rows:
        if not serial:
            continue
        if revoked_at.tzinfo is None:
            revoked_at = revoked_at.replace(tzinfo=timezone.utc)
        revoked = (
            x509.RevokedCertificateBuilder()
            .serial_number(int(str(serial), 16))
            .revocation_date(revoked_at)
            .build()
        )
        builder = builder.add_revoked_certificate(revoked)
    crl = builder.sign(ca_key, hashes.SHA256())
    path = Path(directory) / "ca.crl"
    temporary = path.with_suffix(".crl.tmp")
    temporary.write_bytes(crl.public_bytes(serialization.Encoding.PEM))
    temporary.replace(path)
    return str(path)


def ensure_certificate_revocation_list(directory):
    path = Path(directory) / "ca.crl"
    if not path.is_file():
        write_certificate_revocation_list(directory, [])
    return str(path)


def create_mtls_server_context(directory, certificate_path, private_key_path):
    """Build an HTTPS server context that requires a CA-issued client certificate."""
    directory = Path(directory)
    ca_path = directory / "ca.crt"
    crl_path = Path(ensure_certificate_revocation_list(directory))
    if not hasattr(ssl, "VERIFY_CRL_CHECK_LEAF"):
        raise RuntimeError("Bu Python/OpenSSL sürümü istemci sertifikası iptal kontrolünü desteklemiyor.")

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(str(certificate_path), str(private_key_path))
    context.load_verify_locations(cafile=str(ca_path))
    context.load_verify_locations(cafile=str(crl_path))
    context.verify_mode = ssl.CERT_REQUIRED
    context.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    return context
