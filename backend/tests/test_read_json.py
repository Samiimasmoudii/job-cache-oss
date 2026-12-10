"""queue_io.read_json: the one reader for every small settings/token file."""
from __future__ import annotations

import os
import tempfile
import unittest

import queue_io


class TestReadJson(unittest.TestCase):
    def _read(self, data: bytes) -> dict:
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            with open(p, "wb") as f:
                f.write(data)
            return queue_io.read_json(p)

    def test_plain_and_bom_files_read_the_same(self):
        # A settings file saved by Windows Notepad starts with a UTF-8 BOM.
        self.assertEqual(self._read(b'{"owner_name": "Ana"}'), {"owner_name": "Ana"})
        self.assertEqual(self._read(b'\xef\xbb\xbf{"owner_name": "Ana"}'), {"owner_name": "Ana"})

    def test_broken_files_read_as_empty(self):
        for raw in (b"", b"[]", b"\xff\xfe", b"{", b"[" * 100000):
            self.assertEqual(self._read(raw), {}, raw[:10])
        self.assertEqual(queue_io.read_json(os.path.join(tempfile.gettempdir(), "nope-xyz.json")), {})


if __name__ == "__main__":
    unittest.main()
