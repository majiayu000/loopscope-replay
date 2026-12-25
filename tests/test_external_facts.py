"""An external number needs a source, not just a truthy JSON value."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


def check(facts):
    with tempfile.TemporaryDirectory() as tmp:
        run, article = Path(tmp) / "run.json", Path(tmp) / "article.json"
        run.write_text(json.dumps({"steps": [{"step": 1}, {"step": 2}]}), encoding="utf-8")
        story = {"title": "Example review", "headline": "Reviewed 731 examples.",
                 "summary": {"task": "Review.", "result": "Done."},
                 "phases": [{"title": "Read", "steps": [1, 1]},
                            {"title": "Review", "steps": [2, 2]}], "external": facts}
        article.write_text(json.dumps(story), encoding="utf-8")
        return subprocess.run([sys.executable, SCRIPTS / "check.py", run, article],
                              capture_output=True, text=True, encoding="utf-8")


class ExternalFacts(unittest.TestCase):
    def test_missing_source_cannot_support_a_number(self):
        for source in ["", "  \t\u3000", True, 12, ["label"], {"text": "label"}, None]:
            with self.subTest(source=source):
                result = check([{"value": 731, "source": source}])
                self.assertEqual(result.returncode, 1)
                self.assertIn("external[0]", result.stdout)
                self.assertIn("731' not found", result.stdout)

    def test_malformed_list_or_entry_is_a_validation_error(self):
        for facts, where in [(None, "external:"), ({"value": 731}, "external:"), ([None], "external[0]")]:
            with self.subTest(facts=facts):
                result = check(facts)
                self.assertEqual(result.returncode, 1)
                self.assertIn(where, result.stdout)
                self.assertNotIn("Traceback", result.stderr)

    def test_sources_need_not_be_urls(self):
        for source in ["  Offline report  ", "https://example.org/report"]:
            result = check([{"value": 731, "source": source}])
            self.assertEqual(result.returncode, 0, result.stdout)
