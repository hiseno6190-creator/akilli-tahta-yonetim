
import ipaddress
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID


def get_server_addresses():
    addresses = {"127.0.0.1", "::1"}

    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None):
            address = item[4][0].split("%")[0]
            try:
                ip = ipaddress.ip_address(address)
                if ip.is_private or ip.is_loopback:
                    addresses.add(str(ip))
            except ValueError:
                pass
    except OSError:
        pass

    return addresses


def save_private_key(path, key):
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )

    if os.name != "nt":
        os.chmod(path, 0o600)


def _public_key_bytes(key):
    return key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _server_certificate_is_reusable(
    certificate,
    server_key,
    ca_certificate,
    required_addresses,
    required_dns_names,
):
    now = datetime.now(timezone.utc)
    if certificate.issuer != ca_certificate.subject:
        return False
    if _public_key_bytes(certificate.public_key()) != _public_key_bytes(server_key.public_key()):
        return False
    if certificate.not_valid_before.replace(tzinfo=timezone.utc) > now:
        return False
    if certificate.not_valid_after.replace(tzinfo=timezone.utc) <= now + timedelta(days=30):
        return False

    try:
        san = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value
        eku = certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        ).value
        san_ips = {str(value) for value in san.get_values_for_type(x509.IPAddress)}
        san_dns = set(san.get_values_for_type(x509.DNSName))
        if not set(required_addresses).issubset(san_ips):
            return False
        if not set(required_dns_names).issubset(san_dns):
            return False
        if ExtendedKeyUsageOID.SERVER_AUTH not in eku:
            return False
    except x509.ExtensionNotFound:
        return False

    try:
        ca_certificate.public_key().verify(
            certificate.signature,
            certificate.tbs_certificate_bytes,
            padding.PKCS1v15(),
            certificate.signature_hash_algorithm,
        )
    except Exception:
        return False
    return True


def ensure_tls_certificate(config_dir):
    """Okul CA'sını ve sunucu sertifikasını kalıcı tutar; yalnızca gerektiğinde yeniler."""
    directory = Path(config_dir)
    directory.mkdir(parents=True, exist_ok=True)

    ca_cert_path = directory / "ca.crt"
    ca_key_path = directory / "ca.key"
    server_cert_path = directory / "server.crt"
    server_key_path = directory / "server.key"

    if ca_cert_path.exists() != ca_key_path.exists():
        raise RuntimeError(
            "Sunucu CA sertifikası ve özel anahtarı eşleşmiyor; otomatik CA yenilemesi yapılmadı."
        )

    if ca_cert_path.exists():
        ca_key = serialization.load_pem_private_key(
            ca_key_path.read_bytes(),
            password=None,
        )
        ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
        if _public_key_bytes(ca_key.public_key()) != _public_key_bytes(ca_cert.public_key()):
            raise RuntimeError("Sunucu CA özel anahtarı sertifikayla eşleşmiyor.")
    else:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        subject = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "Akilli Tahta Yonetim Yerel CA")
        ])
        now = datetime.now(timezone.utc)
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    key_cert_sign=True,
                    crl_sign=True,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    content_commitment=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(ca_key, hashes.SHA256())
        )
        save_private_key(ca_key_path, ca_key)
        ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    if server_key_path.exists():
        server_key = serialization.load_pem_private_key(
            server_key_path.read_bytes(),
            password=None,
        )
        if not isinstance(server_key, rsa.RSAPrivateKey):
            raise RuntimeError("Sunucu TLS özel anahtarının türü geçersiz.")
    else:
        server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    addresses = get_server_addresses()
    dns_names = {"localhost", socket.gethostname()}
    reusable = False
    if server_cert_path.exists():
        try:
            existing_cert = x509.load_pem_x509_certificate(server_cert_path.read_bytes())
            reusable = _server_certificate_is_reusable(
                existing_cert,
                server_key,
                ca_cert,
                addresses,
                dns_names,
            )
        except (ValueError, OSError):
            reusable = False

    if not reusable:
        now = datetime.now(timezone.utc)
        san_items = [
            x509.IPAddress(ipaddress.ip_address(address))
            for address in sorted(addresses)
        ]
        san_items.extend(x509.DNSName(name) for name in sorted(dns_names))
        subject = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "Akilli Tahta Yonetim Sunucusu")
        ])
        server_cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(ca_cert.subject)
            .public_key(server_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=825))
            .add_extension(x509.SubjectAlternativeName(san_items), critical=False)
            .add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False,
            )
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(ca_key, hashes.SHA256())
        )
        server_cert_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))

    save_private_key(server_key_path, server_key)
    if os.name != "nt":
        os.chmod(ca_key_path, 0o600)
        os.chmod(server_key_path, 0o600)
        os.chmod(ca_cert_path, 0o644)
        os.chmod(server_cert_path, 0o644)

    return {
        "certificate": str(server_cert_path),
        "private_key": str(server_key_path),
        "ca_certificate": str(ca_cert_path),
    }
