"""在线底图凭据目录测试；不接触真实用户密钥。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data.credential_store import credential_directory, load_credentials, save_credentials


class CredentialStoreTest(unittest.TestCase):
    def test_credentials_are_kept_outside_project_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, patch.dict(
            "os.environ", {"LOCALAPPDATA": temporary}, clear=False,
        ):
            save_credentials("test-tianditu", "test-esri")
            folder = credential_directory()
            self.assertEqual(folder, Path(temporary) / "PPSM" / "lidar_platform" / "credentials")
            self.assertEqual(load_credentials(), ("test-tianditu", "test-esri"))
            self.assertEqual((folder / "tianditu.key").read_text(), "test-tianditu")
            self.assertEqual((folder / "esri.key").read_text(), "test-esri")
            save_credentials("", "")
            self.assertFalse((folder / "tianditu.key").exists())
            self.assertFalse((folder / "esri.key").exists())


if __name__ == "__main__":
    unittest.main()
