"""Native parsers retain the same step dictionaries through report finishing."""
import json
import sys
import unittest
from test_pipeline import FIX, SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class ExtractStepStorage(unittest.TestCase):
    def test_native_steps_are_not_rebuilt_for_key_order(self):
        for filename, parser in (("codex.jsonl", extract.parse_codex),
                                 ("claude.jsonl", extract.parse_claude)):
            with self.subTest(filename=filename):
                rows = [json.loads(line) for line in (FIX / filename).read_text().splitlines()]
                parsed = parser(rows, extract.Redactor("/Users/alice/proj", "/Users/alice"))
                original = tuple(parsed["steps"])
                result = extract.finish(parsed)
                self.assertEqual(len(original), len(result["steps"]))
                for i, (before, after) in enumerate(zip(original, result["steps"]), 1):
                    self.assertEqual(next(iter(after)), "step")
                    self.assertEqual(after["step"], i)
                    self.assertIs(before, after)

    def test_handbuilt_steps_keep_original_report_order(self):
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text().splitlines()]
        def parse():
            return extract.parse_codex(rows, extract.Redactor("/Users/alice/proj", "/Users/alice"))
        expected = extract.finish(parse())
        alternate = parse()
        for step in alternate["steps"]:
            step.pop("step", None)
        actual = extract.finish(alternate)
        self.assertEqual(json.dumps(actual), json.dumps(expected))
