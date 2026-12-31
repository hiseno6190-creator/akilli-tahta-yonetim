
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
    rediscover_server,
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

    @patch("agent.agent.discover_server", return_value="https://192.168.1.25:8000")
    @patch("agent.agent.create_ssl_context", return_value="verified-context")
    @patch("agent.agent.open_url")
    def test_rediscovery_switches_only_after_verified_health_check(
        self, mock_open_url, mock_context, mock_discover
    ):
        response = MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        response.__exit__.return_value = None
        mock_open_url.return_value = response

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({
                "server_url": "https://192.168.1.10:8000",
                "agent_token": "keep-this-token",
                "ca_certificate_path": "/etc/akilli-tahta-agent/certs/ca.crt",
            }), encoding="utf-8")

            url, context, changed = rediscover_server(
                "https://192.168.1.10:8000",
                "/etc/akilli-tahta-agent/certs/ca.crt",
                config_path=path,
            )

            saved = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(url, "https://192.168.1.25:8000")
        self.assertEqual(context, "verified-context")
        self.assertTrue(changed)
        self.assertEqual(saved["server_url"], url)
        self.assertEqual(saved["agent_token"], "keep-this-token")
        mock_discover.assert_called_once()

    @patch("agent.agent.discover_server", return_value="https://192.168.1.25:8000")
    @patch("agent.agent.create_ssl_context", side_effect=ValueError("CA doğrulaması başarısız"))
    def test_rediscovery_rejects_server_with_untrusted_certificate(
        self, mock_context, mock_discover
    ):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({
                "server_url": "https://192.168.1.10:8000",
                "agent_token": "keep-this-token",
            }), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "CA doğrulaması başarısız"):
                rediscover_server(
                    "https://192.168.1.10:8000",
                    "/path/to/school-ca.crt",
                    config_path=path,
                )

            saved = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(saved["server_url"], "https://192.168.1.10:8000")

    @patch("agent.agent.discover_server", return_value=None)
    @patch("agent.agent.create_ssl_context", return_value="current-context")
    def test_rediscovery_keeps_current_server_when_no_announcement(
        self, mock_context, mock_discover
    ):
        url, context, changed = rediscover_server(
            "https://192.168.1.10:8000",
            "/path/to/school-ca.crt",
        )
        self.assertEqual(url, "https://192.168.1.10:8000")
        self.assertEqual(context, "current-context")
        self.assertFalse(changed)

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
                "Desteklenmiyor",
            )



if __name__ == "__main__":
    unittest.main()
