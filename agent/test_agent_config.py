
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.agent import load_config


class AgentConfigTests(unittest.TestCase):

    def create_config(self, directory, mac_address=None):
        config = {
            "server_url": "https://example.com",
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
