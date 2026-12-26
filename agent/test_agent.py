
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.agent import (
    get_mac_address,
    get_local_ip,
    load_config,
    send_heartbeat,
)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.identity_patcher = patch(
            "agent.agent.get_device_identity",
            return_value={
                "device_id": "test-device",
                "mac_address": "aa:bb:cc:dd:ee:01",
            },
        )
        self.identity_patcher.start()
        self.addCleanup(self.identity_patcher.stop)

    def create_config(self, data):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data = dict(data)
        data.setdefault(
            "device_mac_address",
            "aa:bb:cc:dd:ee:01",
        )
        config_path = Path(temp_dir.name) / "config.json"
        config_path.write_text(
            json.dumps(data),
            encoding="utf-8"
        )

        return config_path

    def test_valid_config(self):
        path = self.create_config({
            "server_url": "http://127.0.0.1:8000/",
            "agent_token": "test-token",
            "interval_seconds": 60,
        })

        config = load_config(path)

        self.assertEqual(
            config["server_url"],
            "http://127.0.0.1:8000"
        )
        self.assertEqual(config["agent_token"], "test-token")
        self.assertEqual(config["interval_seconds"], 60)

    def test_missing_token(self):
        path = self.create_config({
            "server_url": "http://127.0.0.1:8000"
        })

        with self.assertRaises(ValueError):
            load_config(path)

    def test_invalid_server_url(self):
        path = self.create_config({
            "server_url": "sunucu-adresi",
            "agent_token": "test-token",
        })

        with self.assertRaises(ValueError):
            load_config(path)

    def test_interval_below_minimum(self):
        path = self.create_config({
            "server_url": "http://127.0.0.1:8000",
            "agent_token": "test-token",
            "interval_seconds": 10,
        })

        with self.assertRaises(ValueError):
            load_config(path)

    def test_missing_config_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "missing.json"

            with self.assertRaises(FileNotFoundError):
                load_config(path)

    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device-id",
            "mac_address": "00:11:22:33:44:55",
        },
    )
    def test_mac_address_format(self, mock_identity):
        self.assertEqual(
            get_mac_address(),
            "00:11:22:33:44:55"
        )

    @patch("agent.agent.socket.socket")
    def test_local_ip(self, mock_socket):
        sock = mock_socket.return_value
        sock.getsockname.return_value = ("192.168.1.20", 0)

        result = get_local_ip("http://127.0.0.1:8000")

        self.assertEqual(result, "192.168.1.20")
        sock.close.assert_called_once()

    @patch("agent.agent.urllib.request.urlopen")
    @patch("agent.agent.get_local_ip", return_value="192.168.1.20")
    @patch(
        "agent.agent.get_device_identity",
        return_value={
            "device_id": "test-device-id",
            "mac_address": "00:11:22:33:44:55",
        },
    )
    def test_heartbeat_request(
        self, mock_identity, mock_ip, mock_urlopen
    ):
        response = MagicMock()
        response.read.return_value = json.dumps({
            "durum": "connected",
            "tahta": "Test Tahtası"
        }).encode("utf-8")

        mock_urlopen.return_value.__enter__.return_value = response

        result = send_heartbeat(
            "http://127.0.0.1:8000",
            "test-token"
        )

        self.assertEqual(result["durum"], "connected")

        request = mock_urlopen.call_args[0][0]

        self.assertEqual(
            request.full_url,
            "http://127.0.0.1:8000/agent/heartbeat"
        )
        self.assertEqual(
            request.get_header("X-agent-token"),
            "test-token"
        )

        payload = json.loads(request.data.decode("utf-8"))

        self.assertEqual(
            payload["device_id"],
            "test-device-id"
        )
        self.assertEqual(
            payload["mac_address"],
            "00:11:22:33:44:55"
        )
        self.assertEqual(
            payload["ip_address"],
            "192.168.1.20"
        )

    def test_pardus_operating_system_detection(self):
        from unittest.mock import patch
        from agent.telemetry import get_operating_system_name

        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            return_value={
                "ID": "pardus",
                "ID_LIKE": "debian",
                "PRETTY_NAME": "Pardus 23",
            },
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Pardus",
            )

    def test_other_linux_distribution_detection(self):
        from unittest.mock import patch
        from agent.telemetry import get_operating_system_name

        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            return_value={
                "ID": "ubuntu",
                "ID_LIKE": "debian",
                "PRETTY_NAME": "Ubuntu 24.04 LTS",
            },
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Ubuntu 24.04 LTS",
            )


if __name__ == "__main__":
    unittest.main()
