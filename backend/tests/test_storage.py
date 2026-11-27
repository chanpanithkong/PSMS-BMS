import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from storage import root, store


class PrivateStorageTests(unittest.TestCase):
    def test_repeated_upload_keeps_distinct_private_objects(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, PRIVATE_STORAGE=folder):
            first = store(b"original")
            second = store(b"updated")
            self.assertNotEqual(first, second)
            self.assertEqual((root() / first).read_bytes(), b"original")
            self.assertEqual((root() / second).read_bytes(), b"updated")
