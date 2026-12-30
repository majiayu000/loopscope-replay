"""First-time report exports create their designated output directory."""
import json
import os
import stat
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import mock_open, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from report_output import write_report


class ExtractOutputDirectory(unittest.TestCase):
    def test_open_only_after_missing_parents_are_created(self):
        report = {"steps": [{"text": "核对", "tokens": 2}]}
        expected = json.dumps(report, ensure_ascii=False, indent=1)
        for destination, exists in ((Path("OUT/run.json"), False),
                                    (Path("OUT/nested/run.json"), False),
                                    (Path("ready/run.json"), True)):
            with self.subTest(destination=destination):
                dirs = {destination.parent} if exists else set()
                writer = mock_open()

                def mkdir(path, *, parents, exist_ok):
                    self.assertEqual(path, destination.parent)
                    self.assertTrue(parents)
                    self.assertTrue(exist_ok)
                    dirs.add(path)

                def open_output(path, mode, *, encoding):
                    if path.parent not in dirs:
                        raise FileNotFoundError(str(path.parent))
                    self.assertEqual(path, destination)
                    return writer(path, mode, encoding=encoding)

                with patch.object(Path, "mkdir", mkdir), patch.object(Path, "open", open_output), \
                        patch.object(os, "fstat", return_value=SimpleNamespace(st_mode=stat.S_IFREG)):
                    write_report(report, destination)
                self.assertEqual(dirs, {destination.parent})
                writer.assert_called_once_with(destination, "w", encoding="utf-8")
                actual = "".join(call.args[0] for call in writer.return_value.write.call_args_list)
                self.assertEqual(actual, expected)

    def test_invalid_report_does_not_create_directories(self):
        with patch.object(Path, "mkdir") as mkdir, patch.object(Path, "open") as opened:
            with self.assertRaisesRegex(SystemExit, "expected a finite JSON number"):
                write_report({"measurement": float("nan")}, "OUT/nested/run.json")
        mkdir.assert_not_called()
        opened.assert_not_called()
