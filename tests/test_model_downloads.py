import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.preparer_modeles import download


class ModelDownloadTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "model.safetensors"

    @patch("scripts.preparer_modeles.requests.get")
    def test_valid_existing_file_works_offline(self, get):
        self.path.write_bytes(b"valid weights")
        download("owner/model", self.path.name, self.path, hashlib.sha256(b"valid weights").hexdigest())
        get.assert_not_called()

    @patch("scripts.preparer_modeles.requests.get")
    def test_corrupt_download_never_replaces_installed_file(self, get):
        self.path.write_bytes(b"previous weights")
        response = Mock()
        response.iter_content.return_value = [b"corrupt"]
        get.return_value.__enter__.return_value = response
        with self.assertRaises(RuntimeError):
            download("owner/model", self.path.name, self.path, hashlib.sha256(b"new weights").hexdigest())
        self.assertEqual(self.path.read_bytes(), b"previous weights")

    @patch("scripts.preparer_modeles.requests.get")
    def test_verified_download_activates_file(self, get):
        response = Mock()
        response.iter_content.return_value = [b"new ", b"weights"]
        get.return_value.__enter__.return_value = response
        download("owner/model", self.path.name, self.path, hashlib.sha256(b"new weights").hexdigest())
        self.assertEqual(self.path.read_bytes(), b"new weights")
        self.assertFalse(self.path.with_name(self.path.name + ".part").exists())
