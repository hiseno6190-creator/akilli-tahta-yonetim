import json
import tempfile
import unittest
import uuid

from pathlib import Path

from agent.identity import (
    get_device_identity,
    get_or_create_device_id,
    get_physical_mac_address,
)


class IdentityTests(unittest.TestCase):

    def create_interface(
        self,
        root,
        name,
        mac,
        state,
        physical=True,
    ):
        interface = root / name
        interface.mkdir(parents=True)

        if physical:
            (interface / "device").mkdir()

        (interface / "address").write_text(
            mac,
            encoding="utf-8",
        )

        (interface / "operstate").write_text(
            state,
            encoding="utf-8",
        )

    def test_first_run_creates_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            device_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            self.assertTrue(path.exists())

            self.assertEqual(
                str(uuid.UUID(device_id)),
                device_id,
            )

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(
                saved,
                {
                    "device_id": device_id,
                    "mac_address": "aa:bb:cc:dd:ee:01",
                },
            )

    def test_identity_is_stable_after_restart(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            first_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            second_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            self.assertEqual(first_id, second_id)

    def test_two_boards_get_different_identities(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            board_a = Path(temp_dir) / "board_a.json"
            board_b = Path(temp_dir) / "board_b.json"

            first_id = get_or_create_device_id(
                board_a,
                "AA:BB:CC:DD:EE:01",
            )

            second_id = get_or_create_device_id(
                board_b,
                "AA:BB:CC:DD:EE:02",
            )

            self.assertNotEqual(first_id, second_id)

    def test_changed_mac_creates_new_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            first_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            second_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:02",
            )

            self.assertNotEqual(first_id, second_id)

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(
                saved["mac_address"],
                "aa:bb:cc:dd:ee:02",
            )

    def test_hardware_uuid_change_rotates_device_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"
            first = get_or_create_device_id(path, "AA:BB:CC:DD:EE:01", "11111111-1111-4111-8111-111111111111")
            second = get_or_create_device_id(path, "AA:BB:CC:DD:EE:01", "22222222-2222-4222-8222-222222222222")
            self.assertNotEqual(first, second)

    def test_invalid_mac_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            with self.assertRaises(ValueError):
                get_or_create_device_id(
                    path,
                    "00:00:00:00:00:00",
                )

    def test_detects_single_active_physical_mac(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)

            self.create_interface(
                root,
                "enp1s0",
                "AA:BB:CC:DD:EE:01",
                "up",
            )

            self.create_interface(
                root,
                "lo",
                "00:00:00:00:00:00",
                "unknown",
                physical=False,
            )

            self.assertEqual(
                get_physical_mac_address(root),
                "aa:bb:cc:dd:ee:01",
            )

    def test_ignores_virtual_interfaces(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)

            self.create_interface(
                root,
                "enp1s0",
                "AA:BB:CC:DD:EE:01",
                "up",
            )

            self.create_interface(
                root,
                "docker0",
                "02:42:AC:11:00:02",
                "up",
                physical=False,
            )

            self.assertEqual(
                get_physical_mac_address(root),
                "aa:bb:cc:dd:ee:01",
            )

    def test_rejects_multiple_active_physical_interfaces(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)

            self.create_interface(
                root,
                "enp1s0",
                "AA:BB:CC:DD:EE:01",
                "up",
            )

            self.create_interface(
                root,
                "enp2s0",
                "AA:BB:CC:DD:EE:02",
                "up",
            )

            with self.assertRaises(RuntimeError):
                get_physical_mac_address(root)

    def test_combined_identity_contains_only_uuid_and_mac(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "net"
            root.mkdir()

            self.create_interface(
                root,
                "enp1s0",
                "AA:BB:CC:DD:EE:01",
                "up",
            )

            identity_path = (
                Path(temp_dir) / "identity.json"
            )

            identity = get_device_identity(
                identity_path,
                root,
            )

            self.assertEqual(
                identity["mac_address"],
                "aa:bb:cc:dd:ee:01",
            )

            self.assertEqual(
                str(uuid.UUID(identity["device_id"])),
                identity["device_id"],
            )

            self.assertEqual(
                set(identity.keys()),
                {"device_id", "mac_address"},
            )

    def test_legacy_identity_keeps_uuid_without_keys(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"
            original_id = str(uuid.uuid4())

            path.write_text(
                json.dumps({
                    "device_id": original_id,
                    "mac_address": "aa:bb:cc:dd:ee:01",
                    "private_key": "old-private-key",
                    "public_key": "old-public-key",
                }),
                encoding="utf-8",
            )

            returned_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(returned_id, original_id)
            self.assertEqual(
                set(saved.keys()),
                {"device_id", "mac_address"},
            )


if __name__ == "__main__":
    unittest.main()
