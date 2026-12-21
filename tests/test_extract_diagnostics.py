import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/extract.py"


class ExtractDiagnostics(unittest.TestCase):
    def test_reports_physical_line_for_malformed_json_without_replacing_output(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "synthetic.jsonl"
            output = Path(temp) / "run.json"
            source.write_text('\n{"type":"session_meta","payload":{}}\n\n{"broken": }\n', encoding="utf-8")
            output.write_text("previous result", encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), str(source), "--out", str(output),
                                     "--no-git-identity", "--home", temp], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("session JSONL line 4: Expecting value", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), "previous result")
