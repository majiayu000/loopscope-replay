"""The site preview must use the same command evidence as the full player."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "csv-replay-en"
spec = importlib.util.spec_from_file_location("loopscope_site_build", ROOT / "site" / "build.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)


class SiteCommandEvidence(unittest.TestCase):
    def test_preview_classifies_command_evidence(self):
        run = json.loads((DEMO / "run.json").read_text(encoding="utf-8"))
        article = json.loads((DEMO / "article.json").read_text(encoding="utf-8"))
        cases = (
            ("pytest -q", None, "unknown"),
            ("cat missing.csv", 1, "command_failed"),
            ("pytest --collect-only", 0, "read"),
            ("pytest --collect-only", 2, "command_failed"),
            ("pytest -q 2>&1", 0, "passed"),
            ("pytest -q", 1, "failed"),
            ("pytest -q", 0, "passed"),
            ("cat sample.csv", 0, "read"),
        )
        for cmd, code, kind in cases:
            with self.subTest(cmd=cmd, code=code):
                candidate = copy.deepcopy(run)
                command = candidate["steps"][0]["calls"][0]["commands"][0]
                command.update(cmd=cmd, exit_code=code)
                site.player.require_run_steps(candidate)
                first = site.highlights(candidate, article)["steps"][0]
                self.assertEqual((first["kind"], first["command"]), (kind, cmd))

    def test_preview_distinguishes_hidden_absent_and_recorded_output(self):
        run = json.loads((DEMO / "run.json").read_text(encoding="utf-8"))
        article = json.loads((DEMO / "article.json").read_text(encoding="utf-8"))
        missing = object()
        for value, expected in ((None, "Output hidden."), (missing, "Output not recorded."),
                                ("", ""), ("first\nsecond", "first\nsecond")):
            with self.subTest(value=value):
                candidate = copy.deepcopy(run)
                command = candidate["steps"][0]["calls"][0]["commands"][0]
                if value is missing:
                    del command["output"]
                else:
                    command["output"] = value
                site.player.require_run_steps(candidate)
                step = site.highlights(candidate, article)["steps"][0]
                self.assertEqual((step["command"], step["kind"], step["detail"]),
                                 (command["cmd"], "read", expected))
