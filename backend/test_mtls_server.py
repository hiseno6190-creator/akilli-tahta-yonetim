import base64
import ssl
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import ExtendedKeyUsageOID

from mtls_server import (
    create_mtls_server_context,
    issue_device_certificate,
    write_certificate_revocation_list,
)
from tls_certificate import ensure_tls_certificate


def test_device_certificate_is_ca_signed_and_bound_to_device_key(tmp_path):
    tls = ensure_tls_certificate(tmp_path)
    device_key = Ed25519PrivateKey.generate()
    public_key = base64.b64encode(
        device_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode("ascii")
    issued = issue_device_certificate(tmp_path, "board-uuid-123", public_key)
    certificate = x509.load_pem_x509_certificate(issued["certificate"].encode("ascii"))
    ca = x509.load_pem_x509_certificate(open(tls["ca_certificate"], "rb").read())
    ca.public_key().verify(
        certificate.signature,
        certificate.tbs_certificate_bytes,
        __import__("cryptography.hazmat.primitives.asymmetric.padding", fromlist=["PKCS1v15"]).PKCS1v15(),
        certificate.signature_hash_algorithm,
    )
    assert certificate.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ) == device_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
    assert usage.digital_signature
    eku = certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.CLIENT_AUTH in eku
    san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "urn:akilli-tahta:device:board-uuid-123" in san.get_values_for_type(
        x509.UniformResourceIdentifier
    )
    assert issued["serial"] == format(certificate.serial_number, "x")


def test_revocation_list_contains_revoked_certificate(tmp_path):
    ensure_tls_certificate(tmp_path)
    serial = "1234abcd"
    path = write_certificate_revocation_list(
        tmp_path, [(serial, datetime.now(timezone.utc))]
    )
    crl = x509.load_pem_x509_crl(open(path, "rb").read())
    assert crl.get_revoked_certificate_by_serial_number(int(serial, 16))


def test_mtls_server_requires_client_certificate_and_crl_check(tmp_path):
    files = ensure_tls_certificate(tmp_path)
    context = create_mtls_server_context(
        tmp_path, files["certificate"], files["private_key"]
    )
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.verify_flags & ssl.VERIFY_CRL_CHECK_LEAF
