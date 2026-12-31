from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from tls_certificate import ensure_tls_certificate


def test_ca_and_server_certificates_are_persistent(tmp_path):
    first = ensure_tls_certificate(tmp_path)
    ca_before = Path(first["ca_certificate"]).read_bytes()
    cert_before = Path(first["certificate"]).read_bytes()
    key_before = Path(first["private_key"]).read_bytes()

    second = ensure_tls_certificate(tmp_path)

    assert Path(second["ca_certificate"]).read_bytes() == ca_before
    assert Path(second["certificate"]).read_bytes() == cert_before
    assert Path(second["private_key"]).read_bytes() == key_before


def test_server_certificate_is_signed_by_persistent_ca(tmp_path):
    files = ensure_tls_certificate(tmp_path)
    ca = x509.load_pem_x509_certificate(Path(files["ca_certificate"]).read_bytes())
    server = x509.load_pem_x509_certificate(Path(files["certificate"]).read_bytes())

    assert server.issuer == ca.subject
    assert server.public_key().public_numbers() == serialization.load_pem_private_key(
        Path(files["private_key"]).read_bytes(), password=None
    ).public_key().public_numbers()
