import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from agent.secure_bootstrap import ensure_ca_certificate


def make_ca(path, common_name="Test Root"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - __import__("datetime").timedelta(minutes=1))
        .not_valid_after(now + __import__("datetime").timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False,
                key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    Path(path).write_bytes(cert.public_bytes(serialization.Encoding.PEM))


class SecureBootstrapTests(unittest.TestCase):
    def test_missing_preprovisioned_ca_fails_closed_without_network_download(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("agent.secure_bootstrap.open_url") as open_url:
                with self.assertRaisesRegex(RuntimeError, "İlk bağlantıda sunucudan CA indirilmez"):
                    ensure_ca_certificate("https://school-server", temp_dir)
                open_url.assert_not_called()

    def test_preprovisioned_ca_is_used_and_pinned(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "trusted-ca.crt"
            make_ca(source)
            response = MagicMock()
            response.status = 200
            response.__enter__.return_value = response
            response.__exit__.return_value = None
            with patch("agent.secure_bootstrap.open_url", return_value=response):
                result = ensure_ca_certificate(
                    "https://school-server", Path(temp_dir) / "agent", source
                )
            self.assertEqual(Path(result).read_bytes(), source.read_bytes())
            pin = Path(temp_dir) / "agent" / "certs" / "ca.sha256"
            self.assertEqual(len(pin.read_text(encoding="ascii").strip()), 64)

    def test_changed_preprovisioned_ca_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "trusted-ca.crt"
            make_ca(source, "Trusted CA")
            response = MagicMock()
            response.status = 200
            response.__enter__.return_value = response
            response.__exit__.return_value = None
            target = Path(temp_dir) / "agent"
            with patch("agent.secure_bootstrap.open_url", return_value=response):
                ensure_ca_certificate("https://school-server", target, source)
                make_ca(source, "Unexpected CA")
                with self.assertRaisesRegex(RuntimeError, "farklı"):
                    ensure_ca_certificate("https://school-server", target, source)

    def test_non_ca_certificate_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "not-ca.crt"
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Leaf")])
            cert = (
                x509.CertificateBuilder()
                .subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - __import__("datetime").timedelta(minutes=1))
                .not_valid_after(now + __import__("datetime").timedelta(days=30))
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
                .sign(key, hashes.SHA256())
            )
            source.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            with self.assertRaisesRegex(RuntimeError, "CA imzalama"):
                ensure_ca_certificate("https://school-server", Path(temp_dir) / "agent", source)


if __name__ == "__main__":
    unittest.main()
