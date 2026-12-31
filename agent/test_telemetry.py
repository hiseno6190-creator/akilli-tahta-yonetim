import unittest
from unittest.mock import patch

from agent.telemetry import get_device_type_info, get_operating_system_name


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
            self.assertEqual(get_operating_system_name(), "Pardus")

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
            self.assertEqual(get_operating_system_name(), "Desteklenmiyor")

    def test_rejects_debian(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            return_value={"ID": "debian", "PRETTY_NAME": "Debian GNU/Linux"},
        ):
            self.assertEqual(get_operating_system_name(), "Desteklenmiyor")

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
            self.assertEqual(get_operating_system_name(), "Desteklenmiyor")

    def test_rejects_non_linux_system(self):
        with patch("agent.telemetry.platform.system", return_value="Windows"):
            self.assertEqual(get_operating_system_name(), "Desteklenmiyor")

    def test_missing_os_release_is_unsupported(self):
        with patch(
            "agent.telemetry.platform.system",
            return_value="Linux",
        ), patch(
            "agent.telemetry.platform.freedesktop_os_release",
            side_effect=OSError("os-release bulunamadı"),
        ):
            self.assertEqual(get_operating_system_name(), "Desteklenmiyor")


class DeviceTypeDetectionTests(unittest.TestCase):

    @patch("agent.telemetry._installed_etap_packages", return_value=[])
    @patch("agent.telemetry._read_dmi_value", return_value="Vestel")
    def test_etap_codename_is_high_confidence(self, _dmi, _packages):
        result = get_device_type_info({
            "ID": "pardus",
            "VERSION_CODENAME": "etap-yirmiuc",
        })
        self.assertEqual(result["device_type"], "etap_smartboard")
        self.assertEqual(result["device_type_confidence"], "high")
        self.assertIn("Pardus ETAP sürüm kodu", result["device_type_evidence"])

    @patch(
        "agent.telemetry._installed_etap_packages",
        return_value=["eta-keyboard", "eta-info"],
    )
    @patch("agent.telemetry._read_dmi_value", return_value=None)
    def test_two_etap_packages_are_high_confidence(self, _dmi, _packages):
        result = get_device_type_info({"ID": "pardus"})
        self.assertEqual(result["device_type"], "etap_smartboard")
        self.assertEqual(result["device_type_confidence"], "high")

    @patch("agent.telemetry._installed_etap_packages", return_value=[])
    @patch("agent.telemetry._read_dmi_value", return_value="Aidata")
    def test_dmi_alone_does_not_prove_etap(self, _dmi, _packages):
        result = get_device_type_info({"ID": "pardus"})
        self.assertEqual(result["device_type"], "pardus_unclassified")
        self.assertEqual(result["device_type_confidence"], "low")

    @patch("agent.telemetry._installed_etap_packages", return_value=[])
    @patch("agent.telemetry._read_dmi_value", return_value=None)
    def test_non_pardus_is_unsupported(self, _dmi, _packages):
        result = get_device_type_info({"ID": "ubuntu"})
        self.assertEqual(result["device_type"], "unsupported")

    @patch("agent.telemetry.platform.system", return_value="Windows")
    def test_non_linux_is_unsupported(self, _system):
        result = get_device_type_info({})
        self.assertEqual(result["device_type"], "unsupported")


if __name__ == "__main__":
    unittest.main()
