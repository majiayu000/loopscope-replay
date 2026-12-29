"""The extractor must not replace an existing report with non-JSON numbers."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from report_output import write_report


class ExtractFiniteOutput(unittest.TestCase):
    def test_nonfinite_report_is_rejected_before_opening_destination(self):
        for token in ("1e400", "-1e400", "NaN", "Infinity", "-Infinity"):
            with self.subTest(token=token), patch.object(Path, "open") as opened:
                report = {"steps": [{"measurement": json.loads(token)}]}
                with self.assertRaisesRegex(SystemExit, "run.json: expected a finite JSON number"):
                    write_report(report, "existing-run.json")
                opened.assert_not_called()

    def test_finite_values_and_similarly_spelled_text_remain_valid(self):
        report = {"steps": [{"values": [0, 1.25, 1e308, -1e308, None, "Infinity", "-Infinity", "NaN"]}]}
        write_report(report, os.devnull)
