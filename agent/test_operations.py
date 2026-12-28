
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from agent.agent import poll_operations


def make_response(payload):
    """urllib.request.urlopen için doğru context manager yanıtı üret."""
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


class AgentOperationTests(unittest.TestCase):

    def test_restart_pxe_prepares_and_schedules_restart(self):
        requests = []

        def fake_urlopen(request, timeout):
            requests.append(request)

            if request.full_url.endswith("/claim"):
                return make_response({
                    "id": 19,
                    "action": "restart_pxe",
                })

            return make_response({"ok": True})

        with patch.dict(
            os.environ,
            {"AKILLI_TAHTA_POWER_ENABLED": "1"},
        ), patch(
            "agent.agent.urllib.request.urlopen",
            side_effect=fake_urlopen,
        ), patch(
            "agent.boot_config.prepare_pxe_boot",
            return_value={
                "success": True,
                "message": "PXE bir sonraki açılış için ayarlandı.",
            },
        ) as prepare, patch(
            "agent.agent.schedule_pxe_restart",
        ) as schedule:

            poll_operations(
                "http://127.0.0.1:8000",
                "test-agent-token",
                "test-device-id",
            )

        prepare.assert_called_once()
        schedule.assert_called_once_with(19)

        result_requests = [
            request
            for request in requests
            if "/result?" in request.full_url
        ]

        self.assertEqual(len(result_requests), 1)
        self.assertIn("state=accepted", result_requests[0].full_url)
        self.assertIn("PXE", result_requests[0].full_url)

    def test_restart_pxe_does_not_restart_when_pxe_fails(self):
        requests = []

        def fake_urlopen(request, timeout):
            requests.append(request)

            if request.full_url.endswith("/claim"):
                return make_response({
                    "id": 20,
                    "action": "restart_pxe",
                })

            return make_response({"ok": True})

        with patch.dict(
            os.environ,
            {"AKILLI_TAHTA_POWER_ENABLED": "1"},
        ), patch(
            "agent.agent.urllib.request.urlopen",
            side_effect=fake_urlopen,
        ), patch(
            "agent.boot_config.prepare_pxe_boot",
            return_value={
                "success": False,
                "message": "PXE kaydı bulunamadı.",
            },
        ), patch(
            "agent.agent.schedule_pxe_restart",
        ) as schedule:

            poll_operations(
                "http://127.0.0.1:8000",
                "test-agent-token",
                "test-device-id",
            )

        schedule.assert_not_called()

        result_requests = [
            request
            for request in requests
            if "/result?" in request.full_url
        ]

        self.assertEqual(len(result_requests), 1)
        self.assertIn("state=failed", result_requests[0].full_url)
        self.assertIn("PXE", result_requests[0].full_url)

    def test_power_commands_remain_disabled_by_default(self):
        with patch.dict(
            os.environ,
            {},
            clear=True,
        ), patch(
            "agent.agent.urllib.request.urlopen",
        ) as urlopen:

            poll_operations(
                "http://127.0.0.1:8000",
                "test-agent-token",
                "test-device-id",
            )

        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
