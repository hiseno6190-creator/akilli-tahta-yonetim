
import ipaddress
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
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


def ensure_tls_certificate(config_dir):
    directory = Path(config_dir)
    directory.mkdir(parents=True, exist_ok=True)

    ca_cert_path = directory / "ca.crt"
    ca_key_path = directory / "ca.key"
    server_cert_path = directory / "server.crt"
    server_key_path = directory / "server.key"

    if ca_cert_path.exists() and ca_key_path.exists():
        ca_key = serialization.load_pem_private_key(
            ca_key_path.read_bytes(),
            password=None,
        )
        ca_cert = x509.load_pem_x509_certificate(
            ca_cert_path.read_bytes()
        )
    else:
        ca_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=3072,
        )

        subject = x509.Name([
            x509.NameAttribute(
                NameOID.COMMON_NAME,
                "Akilli Tahta Yonetim Yerel CA",
            )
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
            .add_extension(
                x509.BasicConstraints(
                    ca=True,
                    path_length=0,
                ),
                critical=True,
            )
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
        ca_cert_path.write_bytes(
            ca_cert.public_bytes(serialization.Encoding.PEM)
        )

    server_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    now = datetime.now(timezone.utc)
    addresses = get_server_addresses()

    san_items = [
        x509.IPAddress(ipaddress.ip_address(address))
        for address in sorted(addresses)
    ]

    san_items.extend([
        x509.DNSName("localhost"),
        x509.DNSName(socket.gethostname()),
    ])

    subject = x509.Name([
        x509.NameAttribute(
            NameOID.COMMON_NAME,
            "Akilli Tahta Yonetim Sunucusu",
        )
    ])

    server_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=825))
        .add_extension(
            x509.SubjectAlternativeName(san_items),
            critical=False,
        )
        .add_extension(
            x509.ExtendedKeyUsage([
                ExtendedKeyUsageOID.SERVER_AUTH
            ]),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(
                ca=False,
                path_length=None,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )

    save_private_key(server_key_path, server_key)
    server_cert_path.write_bytes(
        server_cert.public_bytes(serialization.Encoding.PEM)
    )

    return {
        "certificate": str(server_cert_path),
        "private_key": str(server_key_path),
        "ca_certificate": str(ca_cert_path),
    }
