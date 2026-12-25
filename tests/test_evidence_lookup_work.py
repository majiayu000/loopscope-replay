"""Repeated displayed quantities should not rescan the full evidence set."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
import check


class EvidenceLookupWork(unittest.TestCase):
    def test_repeated_values_reuse_only_the_same_precision(self):
        run = {"steps": [{"step": 1}], "measurements": [963, 0.4321, 37.25]}
        article = {
            "title": "Review results",
            "headline": "Results",
            "summary": {"task": "Inspect examples", "result": "963 rows"},
            "phases": [{"title": "Read", "steps": [1, 1]}],
            "after": [{"paragraphs": ["963 rows and 43.21 percent."] * 128
                                     + ["37.3 seconds", "37.30 seconds"]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_path, art_path = Path(tmp) / "run.json", Path(tmp) / "article.json"
            run_path.write_text(json.dumps(run), encoding="utf-8")
            art_path.write_text(json.dumps(article), encoding="utf-8")
            output = io.StringIO()
            with patch.object(sys, "argv", ["check.py", run_path, art_path]), \
                    patch.object(check, "supported", wraps=check.supported) as lookup, \
                    contextlib.redirect_stdout(output):
                with self.assertRaises(SystemExit) as error:
                    check.main()
                self.assertEqual(error.exception.code, 1)
            self.assertNotIn("'37.3' not found", output.getvalue())
            self.assertIn("'37.30' not found", output.getvalue())
            self.assertIn("after[0].paragraphs[129]", output.getvalue())
            self.assertEqual(lookup.call_count, 4)
