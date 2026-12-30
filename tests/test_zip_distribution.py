"""Distribution checks on synthetic ZIPs; nothing is extracted."""
import io
import unittest
import warnings
from pathlib import Path
from runpy import run_path
from unittest.mock import Mock
from zipfile import BadZipFile, ZipFile


verify = run_path(str(Path(__file__).resolve().parents[1] / "site/verify_zip.py"))["verify"]


class ZipDistribution(unittest.TestCase):
    def setUp(self):
        self.rows = [("LoopScope/tool.py", b"tool payload"), ("LoopScope/demo.txt", b"demo payload")]
        self.sources = {name: Mock(read_bytes=Mock(return_value=data)) for name, data in self.rows}

    def make_zip(self, rows):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # duplicate member control
            for name, data in rows:
                archive.writestr(name, data)
        return stream.getvalue()

    def check(self, payload):
        with ZipFile(io.BytesIO(payload)) as archive:
            verify(archive, self.sources)

    def test_exact_payload_and_crc(self):
        payload = self.make_zip(list(reversed(self.rows)))
        self.check(payload)
        with self.assertRaises(BadZipFile):
            self.check(payload.replace(b"tool payload", b"tool payloae", 1))

    def test_crc_valid_wrong_payloads(self):
        for kind, rows in (
            ("missing", self.rows[:1]),
            ("extra", self.rows + [("LoopScope/undeclared.txt", b"synthetic")]),
            ("duplicate", self.rows + self.rows[:1]),
            ("duplicate replacing another name", self.rows[:1] * 2),
            ("stale", [self.rows[0], (self.rows[1][0], b"old demo")]),
        ):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    self.check(self.make_zip(rows))
