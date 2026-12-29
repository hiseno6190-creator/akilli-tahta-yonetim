
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.agent import load_config


class AgentConfigTests(unittest.TestCase):

    def create_config(self, directory, mac_address=None):
        config = {
            "server_url": "http://127.0.0.1:8000",
            "agent_token": "test-token",
            "interval_seconds": 60,
        }

        if mac_address is not None:
            config["device_mac_address"] = mac_address

        path = Path(directory) / "config.json"

        path.write_text(
            json.dumps(config),
            encoding="utf-8",
        )

        return path

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device",
            "mac_address": "aa:bb:cc:dd:ee:01",
        },
    )
    def test_rejects_different_device_id(self, mock_identity):
        with tempfile.TemporaryDirectory() as directory:
            path = self.create_config(
                directory,
                "aa:bb:cc:dd:ee:01",
            )

            data = json.loads(path.read_text(encoding="utf-8"))
            data["device_id"] = "another-device"
            path.write_text(json.dumps(data), encoding="utf-8")

            with self.assertRaisesRegex(
                ValueError,
                "UUID kimliği eşleşmiyor",
            ):
                load_config(path)

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device",
            "mac_address": "aa:bb:cc:dd:ee:01",
        },
    )
    def test_migrates_legacy_config(self, mock_identity):
        with tempfile.TemporaryDirectory() as directory:
            path = self.create_config(
                directory,
                "aa:bb:cc:dd:ee:01",
            )

            data = json.loads(path.read_text(encoding="utf-8"))
            data.pop("device_id", None)
            path.write_text(json.dumps(data), encoding="utf-8")

            config = load_config(path)

            self.assertEqual(
                config["device_id"],
                "test-device",
            )

            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["device_id"],
                "test-device",
            )

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device",
            "mac_address": "aa:bb:cc:dd:ee:01",
        },
    )
    def test_accepts_matching_mac(self, mock_identity):
        with tempfile.TemporaryDirectory() as directory:
            path = self.create_config(
                directory,
                "AA:BB:CC:DD:EE:01",
            )

            config = load_config(path)

            self.assertEqual(
                config["agent_token"],
                "test-token",
            )

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device",
            "mac_address": "aa:bb:cc:dd:ee:02",
        },
    )
    def test_rejects_different_mac(self, mock_identity):
        with tempfile.TemporaryDirectory() as directory:
            path = self.create_config(
                directory,
                "AA:BB:CC:DD:EE:01",
            )

            with self.assertRaisesRegex(
                ValueError,
                "MAC adresi eşleşmedi",
            ):
                load_config(path)

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device",
            "mac_address": "aa:bb:cc:dd:ee:01",
        },
    )
    def test_rejects_missing_mac(self, mock_identity):
        with tempfile.TemporaryDirectory() as directory:
            path = self.create_config(directory)

            with self.assertRaisesRegex(
                ValueError,
                "MAC adresi eşleşmedi",
            ):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
