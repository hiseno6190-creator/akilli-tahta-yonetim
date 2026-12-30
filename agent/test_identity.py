import base64
import json
import tempfile
import unittest
import uuid

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from agent.identity import (
    get_device_identity,
    get_or_create_device_id,
    get_physical_mac_address,
)


class IdentityTests(unittest.TestCase):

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

            self.assertIn("private_key", saved)
            self.assertIn("public_key", saved)

    def test_identity_is_stable_after_restart(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            first_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            first_data = json.loads(
                path.read_text(encoding="utf-8")
            )

            second_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            second_data = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(first_id, second_id)
            self.assertEqual(
                first_data["private_key"],
                second_data["private_key"],
            )
            self.assertEqual(
                first_data["public_key"],
                second_data["public_key"],
            )

    def test_two_boards_get_different_identities_and_keys(self):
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

            first = json.loads(
                board_a.read_text(encoding="utf-8")
            )
            second = json.loads(
                board_b.read_text(encoding="utf-8")
            )

            self.assertNotEqual(first_id, second_id)
            self.assertNotEqual(
                first["private_key"],
                second["private_key"],
            )
            self.assertNotEqual(
                first["public_key"],
                second["public_key"],
            )

    def test_changed_mac_creates_new_identity_and_keys(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            first_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            first = json.loads(
                path.read_text(encoding="utf-8")
            )

            second_id = get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:02",
            )

            second = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertNotEqual(first_id, second_id)
            self.assertNotEqual(
                first["private_key"],
                second["private_key"],
            )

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

    def test_combined_identity_contains_uuid_mac_and_public_key(self):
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

            self.assertIn("public_key", identity)
            self.assertNotIn("private_key", identity)

    def test_private_key_matches_public_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            private_bytes = base64.b64decode(
                saved["private_key"]
            )

            public_bytes = base64.b64decode(
                saved["public_key"]
            )

            private_key = Ed25519PrivateKey.from_private_bytes(
                private_bytes
            )

            calculated_public = (
                private_key.public_key().public_bytes(
                    encoding=serialization.Encoding.Raw,
                    format=serialization.PublicFormat.Raw,
                )
            )

            self.assertEqual(
                calculated_public,
                public_bytes,
            )

    def test_legacy_identity_gets_key_pair_without_changing_uuid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"
            original_id = str(uuid.uuid4())

            path.write_text(
                json.dumps({
                    "device_id": original_id,
                    "mac_address": "aa:bb:cc:dd:ee:01",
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
            self.assertIn("private_key", saved)
            self.assertIn("public_key", saved)

    def test_corrupt_key_pair_is_regenerated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"
            original_id = str(uuid.uuid4())

            path.write_text(
                json.dumps({
                    "device_id": original_id,
                    "mac_address": "aa:bb:cc:dd:ee:01",
                    "private_key": "invalid",
                    "public_key": "invalid",
                }),
                encoding="utf-8",
            )

            get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(
                saved["device_id"],
                original_id,
            )

            self.assertNotEqual(
                saved["private_key"],
                "invalid",
            )

    def test_identity_file_contains_no_shared_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            get_or_create_device_id(
                path,
                "AA:BB:CC:DD:EE:01",
            )

            saved = json.loads(
                path.read_text(encoding="utf-8")
            )

            self.assertEqual(
                set(saved.keys()),
                {
                    "device_id",
                    "mac_address",
                    "private_key",
                    "public_key",
                },
            )


if __name__ == "__main__":
    unittest.main()
