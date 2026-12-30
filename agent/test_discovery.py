import json
import unittest

from agent.discovery import (
    parse_announcement,
    select_server,
)


class DiscoveryTests(unittest.TestCase):

    def setUp(self):
        self.payload = {
            "protocol": "akilli-tahta-yonetim",
            "protocol_version": 1,
            "message": "server_announcement",
            "server_ip": "192.168.1.10",
            "network": "192.168.1.0/24",
            "api_ready": True,
            "scheme": "https",
            "port": 8000,
        }

    def encode(self, payload):
        return json.dumps(payload).encode("utf-8")

    def test_accepts_valid_private_server(self):
        result = parse_announcement(
            self.encode(self.payload),
            "192.168.1.10",
        )
        self.assertEqual(result, "https://192.168.1.10:8000")

    def test_rejects_different_source_and_server_ip(self):
        result = parse_announcement(
            self.encode(self.payload),
            "192.168.1.20",
        )
        self.assertIsNone(result)

    def test_rejects_http_announcement(self):
        payload = dict(self.payload)
        payload["scheme"] = "http"

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_api_not_ready(self):
        payload = dict(self.payload)
        payload["api_ready"] = False

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_wrong_protocol(self):
        payload = dict(self.payload)
        payload["protocol"] = "another-service"

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_wrong_protocol_version(self):
        payload = dict(self.payload)
        payload["protocol_version"] = 99

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_public_server_ip(self):
        payload = dict(self.payload)
        payload["server_ip"] = "8.8.8.8"
        payload["network"] = "8.8.8.0/24"

        result = parse_announcement(
            self.encode(payload),
            "8.8.8.8",
        )
        self.assertIsNone(result)

    def test_rejects_server_outside_announced_network(self):
        payload = dict(self.payload)
        payload["network"] = "192.168.2.0/24"

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_invalid_port(self):
        payload = dict(self.payload)
        payload["port"] = 70000

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_boolean_port(self):
        payload = dict(self.payload)
        payload["port"] = True

        result = parse_announcement(
            self.encode(payload),
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_rejects_malformed_json(self):
        result = parse_announcement(
            b"{invalid",
            "192.168.1.10",
        )
        self.assertIsNone(result)

    def test_selects_one_server(self):
        result = select_server([
            "https://192.168.1.10:8000",
            "https://192.168.1.10:8000",
        ])

        self.assertEqual(
            result,
            "https://192.168.1.10:8000",
        )

    def test_returns_none_when_no_server_exists(self):
        self.assertIsNone(select_server([]))

    def test_rejects_multiple_servers(self):
        with self.assertRaises(RuntimeError):
            select_server([
                "https://192.168.1.10:8000",
                "https://192.168.1.20:8000",
            ])


if __name__ == "__main__":
    unittest.main()
