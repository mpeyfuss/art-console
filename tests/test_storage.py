import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "page"))
import server


class StorageTests(unittest.TestCase):
    def test_server_refuses_unmounted_userdata_before_writing(self):
        with (
            patch.object(sys, "argv", ["server.py"]),
            patch.object(Path, "is_mount", return_value=False),
            patch.object(server, "Library") as library,
        ):
            with self.assertRaisesRegex(SystemExit, "ART-DATA is not mounted"):
                server.main()
            library.assert_not_called()
