
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.setup_agent import (
    create_config,
    validate_server_url,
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

    def test_accepts_https_server(self):
        result = validate_server_url(
            "https://example.com/"
        )
        self.assertEqual(result, "https://example.com")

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
            validate_server_url("http://example.com")

    def test_rejects_invalid_server_url(self):
        with self.assertRaises(ValueError):
            validate_server_url("sunucu-adresi")

    def test_rejects_url_with_credentials(self):
        with self.assertRaises(ValueError):
            validate_server_url(
                "https://user:password@example.com"
            )

    def test_creates_device_specific_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = create_config(
                temp_dir,
                "https://example.com",
                "test-secret-token",
                60,
            )

            self.assertTrue(config_path.exists())

            config = json.loads(
                config_path.read_text(encoding="utf-8")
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

    def test_does_not_overwrite_existing_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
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
                )

            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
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

    @unittest.skipIf(os.name == "nt", "Linux izin testi")
    def test_config_permissions_are_private(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = create_config(
                temp_dir,
                "https://example.com",
                "test-token",
            )

            directory_mode = stat.S_IMODE(
                config_path.parent.stat().st_mode
            )
            file_mode = stat.S_IMODE(
                config_path.stat().st_mode
            )

            self.assertEqual(directory_mode, 0o700)
            self.assertEqual(file_mode, 0o600)


if __name__ == "__main__":
    unittest.main()
