
import json
import os
import stat
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from pathlib import Path
from unittest.mock import patch

from agent.secure_bootstrap import ensure_device_keypair
from agent.setup_agent import (
    BootstrapUnavailableError,
    bootstrap_agent_with_retry,
    request_enrollment,
    create_config,
    validate_server_url,
    prepare_existing_config,
    find_ca_certificate,
)


class SetupAgentTests(unittest.TestCase):

    def setUp(self):
        self.identity_patcher = patch(
            "agent.setup_agent.get_device_identity",
            return_value={
                "device_id": "test-device-id",
                "mac_address": "aa:bb:cc:dd:ee:01",
            },
        )

        self.identity_patcher.start()
        self.addCleanup(self.identity_patcher.stop)

    def create_test_ca(self, directory):
        ca_path = Path(directory) / "ca.crt"
        ca_path.write_text(
            "TEST CA CERTIFICATE",
            encoding="utf-8",
        )
        return str(ca_path)

    def test_device_keypair_is_unique_and_private(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first = ensure_device_keypair(temp_dir)
            second = ensure_device_keypair(temp_dir)

            self.assertEqual(first["public_key"], second["public_key"])
            self.assertTrue(Path(first["private_key_path"]).is_file())
            self.assertEqual(
                stat.S_IMODE(Path(first["private_key_path"]).stat().st_mode),
                0o600,
            )

    def test_device_keypair_rotates_when_board_identity_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first = ensure_device_keypair(temp_dir, device_id="board-a")
            second = ensure_device_keypair(temp_dir, device_id="board-b")
            self.assertNotEqual(first["public_key"], second["public_key"])
            self.assertEqual(Path(temp_dir, "device.identity").read_text(encoding="utf-8").strip(), "board-b")

    def test_device_keypair_stays_stable_for_same_board_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first = ensure_device_keypair(temp_dir, device_id="board-a")
            second = ensure_device_keypair(temp_dir, device_id="board-a")
            self.assertEqual(first["public_key"], second["public_key"])

    def test_keypair_refuses_orphaned_public_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "device.pub").write_text("orphan", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                ensure_device_keypair(temp_dir)

    def test_find_ca_certificate_uses_environment_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ca_path = self.create_test_ca(temp_dir)
            with patch.dict(os.environ, {"AKILLI_TAHTA_CA_CERT": ca_path}):
                self.assertEqual(
                    find_ca_certificate(),
                    str(Path(ca_path).resolve()),
                )

    def test_find_ca_certificate_returns_none_when_missing(self):
        with patch.dict(os.environ, {"AKILLI_TAHTA_CA_CERT": ""}):
            with patch("agent.setup_agent.Path.is_file", return_value=False):
                self.assertIsNone(find_ca_certificate())

    def test_enrollment_request_signs_server_challenge_without_enrollment_code(self):
        import base64
        from unittest.mock import MagicMock
        private_key = Ed25519PrivateKey.generate()
        public_key = base64.b64encode(private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )).decode("ascii")
        challenge = MagicMock()
        challenge.read.return_value = b'{"challenge_id":"0123456789abcdef0123456789abcdef"}'
        challenge.__enter__.return_value = challenge
        challenge.__exit__.return_value = None
        enrolled = MagicMock()
        enrolled.read.return_value = b'{"agent_token":"server-token"}'
        enrolled.__enter__.return_value = enrolled
        enrolled.__exit__.return_value = None
        with tempfile.TemporaryDirectory() as temp_dir:
            key_path = Path(temp_dir) / "device.key"
            key_path.write_bytes(private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ))
            with patch("agent.setup_agent.create_ssl_context", return_value=object()), \
                 patch("agent.setup_agent.open_url", side_effect=[challenge, enrolled]) as opened:
                token = request_enrollment(
                    "https://server.local", "/tmp/ca.crt", public_key,
                    private_key_path=str(key_path),
                )
        self.assertEqual(token, "server-token")
        payload = json.loads(opened.call_args_list[1].args[0].data.decode("utf-8"))
        self.assertNotIn("enrollment_code", payload)
        private_key.public_key().verify(
            base64.b64decode(payload["signature"]),
            (
                "akilli-tahta-agent-enroll-v1\\n"
                "0123456789abcdef0123456789abcdef\\n"
                "AA:BB:CC:DD:EE:01\\n"
                "test-device-id\\n"
                "1.11.0\\n"
                f"{public_key}"
            ).encode("utf-8"),
        )

    def test_bootstrap_retries_when_server_is_not_ready(self):
        expected = Path("/etc/akilli-tahta-agent/config.json")
        with patch(
            "agent.setup_agent.bootstrap_agent",
            side_effect=[
                BootstrapUnavailableError("Sunucu bulunamadı"),
                expected,
            ],
        ) as bootstrap, patch("agent.setup_agent.time.sleep") as sleep:
            result = bootstrap_agent_with_retry(
                config_directory="/tmp/agent-config",
            )
        self.assertEqual(result, expected)
        self.assertEqual(bootstrap.call_count, 2)
        sleep.assert_called_once_with(15)

    def test_registration_renewal_uses_board_private_key_and_saves_new_token(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            private_key = Ed25519PrivateKey.generate()
            private_path = Path(temp_dir) / "device.key"
            private_path.write_bytes(
                private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                json.dumps({
                    "server_url": "https://school-server",
                    "agent_token": "old-token",
                    "device_private_key_path": str(private_path),
                    "ca_certificate_path": "/etc/akilli-tahta-agent/certs/ca.crt",
                }),
                encoding="utf-8",
            )
            with patch(
                "agent.setup_agent.request_enrollment",
                return_value="new-token",
            ) as enroll:
                from agent.setup_agent import renew_agent_registration
                result = renew_agent_registration(
                    "https://school-server",
                    "/etc/akilli-tahta-agent/certs/ca.crt",
                    config_path,
                )
            saved = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertEqual(result, "new-token")
        self.assertEqual(saved["agent_token"], "new-token")
        self.assertEqual(saved["server_url"], "https://school-server")
        self.assertEqual(enroll.call_args.kwargs["public_key"],
                         __import__("base64").b64encode(
                             private_key.public_key().public_bytes(
                                 encoding=serialization.Encoding.Raw,
                                 format=serialization.PublicFormat.Raw,
                             )
                         ).decode("ascii"))

    def test_accepts_https_server(self):
        result = validate_server_url(
            "https://example.com/"
        )

        self.assertEqual(
            result,
            "https://example.com",
        )

    def test_accepts_local_http_server(self):
        result = validate_server_url(
            "http://127.0.0.1:8000/"
        )

        self.assertEqual(
            result,
            "http://127.0.0.1:8000",
        )

    def test_rejects_remote_http_server(self):
        with self.assertRaises(ValueError):
            validate_server_url(
                "http://example.com"
            )

    def test_rejects_invalid_server_url(self):
        with self.assertRaises(ValueError):
            validate_server_url(
                "sunucu-adresi"
            )

    def test_rejects_url_with_credentials(self):
        with self.assertRaises(ValueError):
            validate_server_url(
                "https://user:password@example.com"
            )

    def test_creates_device_specific_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ca_path = self.create_test_ca(temp_dir)

            config_path = create_config(
                temp_dir,
                "https://example.com",
                "test-secret-token",
                60,
                ca_path,
            )

            self.assertTrue(config_path.exists())

            config = json.loads(
                config_path.read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                config["server_url"],
                "https://example.com",
            )

            self.assertEqual(
                config["agent_token"],
                "test-secret-token",
            )

            self.assertEqual(
                config["device_mac_address"],
                "aa:bb:cc:dd:ee:01",
            )

            self.assertEqual(
                config["interval_seconds"],
                60,
            )

            self.assertEqual(
                config["device_id"],
                "test-device-id",
            )

            self.assertEqual(
                config["ca_certificate_path"],
                str(Path(ca_path).resolve()),
            )

    def test_https_requires_ca_certificate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                create_config(
                    temp_dir,
                    "https://example.com",
                    "test-token",
                )

    def test_missing_ca_certificate_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_ca = (
                Path(temp_dir) / "missing-ca.crt"
            )

            with self.assertRaises(FileNotFoundError):
                create_config(
                    temp_dir,
                    "https://example.com",
                    "test-token",
                    ca_certificate_path=str(missing_ca),
                )

    def test_creates_local_http_config_without_ca(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = create_config(
                temp_dir,
                "http://127.0.0.1:8000",
                "test-token",
            )

            config = json.loads(
                config_path.read_text(
                    encoding="utf-8"
                )
            )

            self.assertIsNone(
                config["ca_certificate_path"]
            )

    def test_does_not_overwrite_existing_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ca_path = self.create_test_ca(temp_dir)
            path = Path(temp_dir) / "config.json"

            path.write_text(
                '{"existing": true}',
                encoding="utf-8",
            )

            with self.assertRaises(FileExistsError):
                create_config(
                    temp_dir,
                    "https://example.com",
                    "test-token",
                    ca_certificate_path=ca_path,
                )

            self.assertEqual(
                json.loads(
                    path.read_text(encoding="utf-8")
                ),
                {"existing": True},
            )

    def test_rejects_empty_token(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                create_config(
                    temp_dir,
                    "https://example.com",
                    "",
                )

    def test_rejects_invalid_interval(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                create_config(
                    temp_dir,
                    "https://example.com",
                    "test-token",
                    10,
                )

    def test_missing_config_returns_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result = prepare_existing_config(temp_dir)

            self.assertEqual(result, "missing")

    def test_matching_mac_preserves_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"

            path.write_text(
                json.dumps({
                    "device_mac_address": "AA:BB:CC:DD:EE:01",
                    "agent_token": "old-token",
                }),
                encoding="utf-8",
            )

            result = prepare_existing_config(temp_dir)

            self.assertEqual(result, "matching")
            self.assertTrue(path.exists())

    def test_different_mac_removes_old_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"

            path.write_text(
                json.dumps({
                    "device_mac_address": "AA:BB:CC:DD:EE:99",
                    "agent_token": "old-board-token",
                }),
                encoding="utf-8",
            )

            result = prepare_existing_config(temp_dir)

            self.assertEqual(result, "removed_stale")
            self.assertFalse(path.exists())

    def test_invalid_json_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"

            path.write_text(
                "{invalid",
                encoding="utf-8",
            )

            with self.assertRaises(RuntimeError):
                prepare_existing_config(temp_dir)

            self.assertTrue(path.exists())

    @unittest.skipIf(
        os.name == "nt",
        "Linux izin testi",
    )
    def test_config_permissions_are_private(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ca_path = self.create_test_ca(temp_dir)

            config_path = create_config(
                temp_dir,
                "https://example.com",
                "test-token",
                ca_certificate_path=ca_path,
            )

            directory_mode = stat.S_IMODE(
                config_path.parent.stat().st_mode
            )

            file_mode = stat.S_IMODE(
                config_path.stat().st_mode
            )

            self.assertEqual(directory_mode, 0o700)
            self.assertEqual(file_mode, 0o600)

    def test_different_device_id_removes_old_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"

            path.write_text(
                json.dumps({
                    "device_mac_address": "aa:bb:cc:dd:ee:01",
                    "device_id": "old-device-id",
                    "agent_token": "old-token",
                }),
                encoding="utf-8",
            )

            result = prepare_existing_config(temp_dir)

            self.assertEqual(result, "removed_stale")
            self.assertFalse(path.exists())

    def test_legacy_config_without_device_id_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"

            path.write_text(
                json.dumps({
                    "device_mac_address": "aa:bb:cc:dd:ee:01",
                    "agent_token": "old-token",
                }),
                encoding="utf-8",
            )

            result = prepare_existing_config(temp_dir)

            self.assertEqual(result, "matching")
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
