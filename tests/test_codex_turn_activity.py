"""Never publish one identified Codex turn's activity as another turn's work."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_codex_turn_prompts import prompt, row, start, usage
from test_pipeline import article, extract, run


def say(text, **fields):
    return row("response_item", type="message", role="assistant",
               content=[{"type": "output_text", "text": text}], **fields)


def check_command():
    return [row("response_item", type="function_call", name="exec_command", call_id="check"),
            row("event_msg", type="item_completed", item={"type": "CommandExecution",
                "id": "check", "command": ["pytest"], "exit_code": 1})]


class CodexTurnActivity(unittest.TestCase):
    def replay(self, *events):
        with tempfile.TemporaryDirectory() as tmp:
            source, story, html = [Path(tmp) / f for f in ("fixture.jsonl", "article.json", "index.html")]
            source.write_text("\n".join(map(json.dumps, [row("session_meta"), *events])), encoding="utf-8")
            result, _, report = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            story.write_text(json.dumps(article(phases=[], steps={})), encoding="utf-8")
            built = run("build.py", report, story, "-o", html)
            self.assertEqual(built.returncode, 0, built.stderr)
            page = html.read_text(encoding="utf-8")
            data = json.loads(re.search(r'<script id="run-data" type="application/json">(.*?)</script>', page, re.S)[1])
            recap = json.loads(re.search(r"const recap = (.+);", page)[1])
            return data["steps"], recap, result.stderr

    def test_following_request_does_not_inherit_previous_turns_reply_or_failure(self):
        steps, recap, _ = self.replay(start("first"), prompt("Check the parser"), usage("first"),
                                      say("The parser failed."), *check_command(),
                                      row("event_msg", type="task_complete", turn_id="first"),
                                      start("second"), prompt("Describe the docs"), say("Docs are ready."),
                                      usage("second"))
        self.assertEqual([s["messages"] for s in steps], [["The parser failed."], ["Docs are ready."]])
        self.assertEqual([[c["tool"] for c in s["calls"]] for s in steps], [["exec_command"], []])
        self.assertEqual(recap["points"], [{"step": 1, "role": "failed", "code": 1}])

    def test_unmeasured_request_does_not_borrow_an_adjacent_step(self):
        for later in ([], [start("third"), say("Later reply"), usage("third")]):
            with self.subTest(later=bool(later)):
                steps, recap, err = self.replay(start("first"), say("Original reply"), usage("first"),
                                                start("interrupted"), say("Incomplete reply"), *check_command(),
                                                row("event_msg", type="turn_aborted", turn_id="interrupted"), *later)
                self.assertEqual([s["messages"] for s in steps],
                                 [["Original reply"]] + ([["Later reply"]] if later else []))
                self.assertTrue(all(not s["calls"] for s in steps))
                self.assertIsNone(recap)
                self.assertIn("without a measured call", err)
                self.assertNotIn("Incomplete reply", err)

    def test_idless_legacy_activity_and_same_turn_tail_remain_visible(self):
        steps, _, _ = self.replay(say("Before measurement"), usage("legacy"), say("Trailing reply"))
        self.assertEqual(steps[0]["messages"], ["Before measurement", "Trailing reply"])

    def test_delayed_measured_call_uses_its_own_pending_activity(self):
        steps, _, _ = self.replay(start("a"), say("Reply A"), start("b"), say("Reply B"),
                                  usage("a"), usage("b"))
        self.assertEqual([s["messages"] for s in steps], [["Reply A"], ["Reply B"]])

    def test_first_context_can_supply_identity_after_anonymous_response_items(self):
        call = row("response_item", type="function_call", name="exec", call_id="wrapper")
        completion = row("event_msg", type="item_completed", item={"type": "CommandExecution",
                         "id": "inner", "command": ["echo ok"], "exit_code": 0})
        steps, _, _ = self.replay(say("Early reply"), call, row("turn_context", turn_id="a"),
                                  completion, usage("a"), start("b"), usage("b"))
        self.assertEqual(steps[0]["messages"], ["Early reply"])
        self.assertEqual(steps[0]["calls"][0]["commands"][0]["cmd"], "echo ok")
        self.assertEqual(steps[1]["calls"], [])

    def test_anonymous_tail_before_first_identified_request_stays_with_legacy_step(self):
        steps, _, _ = self.replay(usage("legacy"), say("Legacy reply"), start("b"),
                                  say("Current reply"), usage("b"))
        self.assertEqual([s["messages"] for s in steps], [["Legacy reply"], ["Current reply"]])
