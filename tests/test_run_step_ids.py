"""Reject ambiguous replay step numbers before checking or rendering."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class RunStepIds(unittest.TestCase):
    def check_and_build(self, rows, phases, expected=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log, story, output = (root / name for name in ("run.json", "article.json", "page.html"))
            log.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": rows}),
                           encoding="utf-8")
            story.write_text(json.dumps(article(
                steps={}, phases=[{"title": "Check", "steps": pair} for pair in phases],
            )), encoding="utf-8")
            output.write_bytes(b"previous replay")
            checked = run("check.py", log, story)
            built = run("build.py", log, story, "-o", output)
            for result in (checked, built):
                diagnostic = result.stdout + result.stderr
                self.assertEqual(result.returncode, 0 if expected is None else 1, diagnostic)
                if expected is not None:
                    self.assertIn(expected, diagnostic)
                    self.assertNotIn("Traceback", diagnostic)
            return output.read_bytes()

    def test_steps_field_must_be_a_list_even_when_empty(self):
        for rows in ({}, "", None, False, 1, {"one": {}}):
            with self.subTest(rows=rows):
                self.assertEqual(self.check_and_build(rows, [], "run.json.steps: expected a list"),
                                 b"previous replay")

    def test_duplicate_id_cannot_link_latest_test_to_an_earlier_row(self):
        rows = [{"step": 1, "calls": []}, {"step": 2, "calls": []},
                {"step": 2, "calls": [{"edits": [], "commands": [
                    {"cmd": "pytest", "exit_code": 0},
                ]}]}]
        self.assertEqual(self.check_and_build(rows, [[1, 1], [2, 2]],
                                              "steps[2].step: duplicate step number 2"),
                         b"previous replay")

    def test_non_integer_missing_or_non_positive_id_is_diagnosed(self):
        for value in (True, False, "1", 1.0, None, 0, -1, 2**53):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([{"step": value, "calls": []}],
                                     [[1, 1]], "steps[0].step: expected a positive safe integer"),
                                 b"previous replay")
        self.assertEqual(self.check_and_build([{"calls": []}],
                             [[1, 1]], "steps[0].step: expected a positive safe integer"),
                         b"previous replay")

    def test_valid_ids_keep_existing_empty_single_and_sparse_exports(self):
        for ids, phases in [([], []), ([1], [[1, 1]]),
                             ([1, 2, 3], [[1, 1], [2, 3]]),
                             ([4, 1, 7], [[1, 1], [4, 7]]),
                             ([2**53 - 1], [[2**53 - 1, 2**53 - 1]])]:
            with self.subTest(ids=ids):
                result = self.check_and_build([{"step": n, "calls": []} for n in ids], phases)
                self.assertIn(b'<html lang="en">', result)

    def test_command_status_cannot_turn_json_false_into_a_passing_retry(self):
        def step(n, fields):
            return {"step": n, "calls": [{"edits": [], "commands": [{"cmd": "pytest", **fields}]}]}

        first = step(1, {"exit_code": 1})
        where = "steps[1].calls[0].commands[0].exit_code: expected a safe integer or null"
        for fields in [{}, *({"exit_code": v} for v in
                         (False, True, "0", 0.5, [], {}, -(2**53), 2**53))]:
            with self.subTest(fields=fields):
                page = self.check_and_build([first, step(2, fields)], [[1, 1], [2, 2]], where)
                self.assertEqual(page, b"previous replay")

        for value, expected in ((0, "repeat"), (None, "unknown"), (1, "failed"), (-9, "failed")):
            with self.subTest(value=value):
                page = self.check_and_build([first, step(2, {"exit_code": value})], [[1, 1], [2, 2]])
                recap = json.loads(re.search(rb"const recap = (.+);", page)[1])
                self.assertEqual((recap["state"], recap["points"][-1]["code"]), (expected, value))

    def test_omitted_calls_match_an_explicit_empty_list(self):
        for ids, phases in (([1], [[1, 1]]), ([2, 5], [[2, 2], [5, 5]])):
            with self.subTest(ids=ids):
                rows = [{"step": n, "input": 40, "messages": []} for n in ids]
                explicit = [dict(row, calls=[]) for row in rows]
                self.assertEqual(self.check_and_build(rows, phases),
                                 self.check_and_build(explicit, phases))

    def test_explicit_invalid_calls_remain_invalid(self):
        for value in (None, {}, "none"):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([{"step": 1, "calls": value}], [[1, 1]],
                                                      "steps[0].calls: expected a list"),
                                 b"previous replay")

    def test_imported_messages_are_lists_of_text(self):
        for value, diagnostic in ((None, "steps[0].messages: expected a list"),
                                  ("OK", "steps[0].messages: expected a list"),
                                  (["first", None], "steps[0].messages[1]: expected text")):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([{"step": 1, "messages": value}], [[1, 1]],
                                                      diagnostic), b"previous replay")
        row = {"step": 1}
        for fields in ({}, {"messages": []}, {"messages": ["first", "second"]}):
            with self.subTest(fields=fields):
                valid = self.check_and_build([dict(row, **fields)], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', valid, re.S)
                embedded = json.loads(block[1])["steps"][0]
                if "messages" in fields:
                    self.assertEqual(embedded["messages"], fields["messages"])
                else:
                    self.assertNotIn("messages", embedded)

    def test_imported_edit_path_must_be_text(self):
        def row(fields):
            return {"step": 1, "calls": [{"commands": [], "edits": [fields]}]}

        for fields in ({}, *({"path": value} for value in (None, False, 12, [], {}))):
            with self.subTest(fields=fields):
                self.assertEqual(self.check_and_build([row(fields)], [[1, 1]],
                    "steps[0].calls[0].edits[0].path: expected text"), b"previous replay")
        for path in ("", "fixture.txt", "目录/示例.py"):
            with self.subTest(path=path):
                page = self.check_and_build([row({"path": path})], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)
                self.assertEqual(json.loads(block[1])["steps"][0]["calls"][0]["edits"], [{"path": path}])

    def test_optional_edit_diff_preserves_path_only_replay(self):
        def row(fields):
            return {"step": 1, "calls": [{"commands": [], "edits": [{"path": "demo.py", **fields}]}]}

        for value in (None, [], {}, False, 1):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([row({"diff": value})], [[1, 1]],
                    "steps[0].calls[0].edits[0].diff: expected text"), b"previous replay")
        for fields in ({}, {"diff": ""}, {"diff": "+example\n-old"}):
            with self.subTest(fields=fields):
                page = self.check_and_build([row(fields)], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)
                self.assertEqual(json.loads(block[1])["steps"][0]["calls"][0]["edits"],
                                 [{"path": "demo.py", **fields}])

    def test_omitted_edits_match_an_explicit_empty_list(self):
        rows = [
            {"step": 1, "calls": [{"commands": [{"cmd": "pytest", "exit_code": 1}]}]},
            {"step": 2, "calls": [{"commands": [{"cmd": "pytest", "exit_code": 0}]}]},
        ]
        explicit = [{"step": row["step"], "calls": [dict(call, edits=[]) for call in row["calls"]]}
                    for row in rows]
        phases = [[1, 1], [2, 2]]
        self.assertEqual(self.check_and_build(rows, phases),
                         self.check_and_build(explicit, phases))

    def test_imported_edits_require_a_list_of_objects(self):
        for edits, diagnostic in ((None, "steps[0].calls[0].edits: expected a list"),
                                  ({}, "steps[0].calls[0].edits: expected a list"),
                                  (["demo.py"], "steps[0].calls[0].edits[0]: expected an object")):
            with self.subTest(edits=edits):
                row = {"step": 1, "calls": [{"commands": [], "edits": edits}]}
                self.assertEqual(self.check_and_build([row], [[1, 1]], diagnostic), b"previous replay")

    def test_imported_command_requires_text(self):
        def row(fields):
            return {"step": 1, "calls": [{"commands": [{"exit_code": 0, **fields}]}]}

        for fields in ({}, *({"cmd": value} for value in (None, False, 12, [], {}))):
            with self.subTest(fields=fields):
                self.assertEqual(self.check_and_build([row(fields)], [[1, 1]],
                    "steps[0].calls[0].commands[0].cmd: expected text"), b"previous replay")
        for text in ("", "pytest", "echo 演示"):
            with self.subTest(text=text):
                page = self.check_and_build([row({"cmd": text})], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)
                self.assertEqual(json.loads(block[1])["steps"][0]["calls"][0]["commands"][0]["cmd"], text)

    def test_command_types_are_optional_lists_of_text(self):
        def row(fields):
            cmd = {"cmd": "pytest", "exit_code": 0, **fields}
            return {"step": 1, "calls": [{"commands": [cmd]}]}

        where = "steps[0].calls[0].commands[0].types"
        for value in ("read", "", {}, 1, False):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([row({"types": value})], [[1, 1]],
                    where + ": expected a list of text labels or null"), b"previous replay")
        for value in (None, {}, 1, False):
            with self.subTest(item=value):
                self.assertEqual(self.check_and_build([row({"types": ["read", value]})], [[1, 1]],
                    where + "[1]: expected text"), b"previous replay")
        for fields in ({}, {"types": None}, {"types": []}, {"types": ["read", "custom"]}):
            with self.subTest(fields=fields):
                page = self.check_and_build([row(fields)], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)
                self.assertEqual(json.loads(block[1])["steps"][0]["calls"][0]["commands"][0],
                                 row(fields)["calls"][0]["commands"][0])

    def test_optional_other_tools_are_named_records(self):
        def row(fields):
            return {"step": 1, "calls": [{"commands": [], **fields}]}

        where = "steps[0].calls[0].other"
        for value in ("wait", {}, False, 1):
            with self.subTest(value=value):
                self.assertEqual(self.check_and_build([row({"other": value})], [[1, 1]],
                    where + ": expected a list of tool records or null"), b"previous replay")
        for item in (None, "wait", {}, {"type": 7}):
            with self.subTest(item=item):
                self.assertEqual(self.check_and_build([row({"other": [item]})], [[1, 1]],
                    where + "[0].type: expected text"), b"previous replay")
        for fields in ({}, {"other": None}, {"other": []},
                       {"other": [{"type": "wait"}, {"type": "custom", "extra": "kept"}]}):
            with self.subTest(fields=fields):
                page = self.check_and_build([row(fields)], [[1, 1]])
                block = re.search(rb'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)
                actual = json.loads(block[1])["steps"][0]["calls"][0]
                self.assertEqual(actual, {"edits": [], **row(fields)["calls"][0]})
