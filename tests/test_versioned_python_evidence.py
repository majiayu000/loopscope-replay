"""Minor-version Python executables run the same unittest and pytest modules."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


class VersionedPythonEvidence(unittest.TestCase):
    def test_run_and_informational_commands_in_the_exported_player(self):
        commands = (
            ("python3.12 -m unittest discover", 1),
            ("edit", None),
            ("python3.12 -m unittest discover", 0),
            ("cd src && /opt/tools/python3.9 -m pytest -q", 0),
            ("python3.13 -m unittest --help", 0),
            ("python3.12 -m pytest --collect-only", 0),
            ("python3x12 -m unittest", 0),
            ("python3.12-config -m pytest", 0),
        )
        steps = []
        for n, (cmd, code) in enumerate(commands, 1):
            edit = cmd == "edit"
            steps.append({"step": n, "calls": [{
                "edits": [{"path": "sample.py"}] if edit else [],
                "commands": [] if edit else [{"cmd": cmd, "exit_code": code}],
            }]})
        with tempfile.TemporaryDirectory() as tmp:
            source, article, page = (Path(tmp) / f for f in ("run.json", "article.json", "replay.html"))
            source.write_text(json.dumps({"agent": "Synthetic", "steps": steps}), encoding="utf-8")
            article.write_text(json.dumps({"lang": "en", "title": "Suite replay", "phases": [
                {"title": "Review and test", "steps": [1, len(steps)]}]}), encoding="utf-8")
            built = run("build.py", source, article, "-o", page)
            self.assertEqual(built.returncode, 0, built.stderr)
            html = page.read_text(encoding="utf-8")
        self.assertEqual(json.loads(re.search(r"const tests = (.*);", html)[1]), [[1, 1], [3, 0], [4, 0]])
        recap = json.loads(re.search(r"const recap = (.*);", html)[1])
        self.assertEqual(recap["state"], "repeat")
        self.assertEqual([(p["step"], p["role"]) for p in recap["points"]], [(1, "failed"), (2, "edit"), (3, "repeat")])
        self.assertIn("3 test runs", html)
