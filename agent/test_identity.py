
import tempfile
import unittest
import uuid
from pathlib import Path

from agent.identity import get_or_create_device_id


class IdentityTests(unittest.TestCase):

    def test_first_run_creates_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            device_id = get_or_create_device_id(path)

            self.assertTrue(path.exists())
            self.assertEqual(str(uuid.UUID(device_id)), device_id)

    def test_identity_is_stable_after_restart(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "identity.json"

            first_id = get_or_create_device_id(path)
            second_id = get_or_create_device_id(path)

            self.assertEqual(first_id, second_id)

    def test_two_boards_get_different_identities(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            board_a = Path(temp_dir) / "board_a.json"
            board_b = Path(temp_dir) / "board_b.json"

            first_id = get_or_create_device_id(board_a)
            second_id = get_or_create_device_id(board_b)

            self.assertNotEqual(first_id, second_id)


if __name__ == "__main__":
    unittest.main()
