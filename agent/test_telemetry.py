
import unittest
from unittest.mock import patch

from agent.telemetry import get_operating_system_name


class OperatingSystemDetectionTests(unittest.TestCase):

    def test_recognizes_pardus(self):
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

    def test_rejects_ubuntu(self):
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

    def test_rejects_debian(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            return_value={
                "ID": "debian",
                "PRETTY_NAME": "Debian GNU/Linux",
            },
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Desteklenmiyor",
            )

    def test_does_not_guess_from_pretty_name(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            return_value={
                "ID": "debian",
                "PRETTY_NAME": "Pardus tabanlı olmayan sistem",
            },
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Desteklenmiyor",
            )

    def test_rejects_non_linux_system(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Windows",
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Desteklenmiyor",
            )

    def test_missing_os_release_is_unsupported(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            side_effect=OSError("os-release bulunamadı"),
        ):
            self.assertEqual(
                get_operating_system_name(),
                "Desteklenmiyor",
            )


if __name__ == "__main__":
    unittest.main()
