"""A response-only request must not inherit another turn's working directory."""
import io
import json
import sys
import unittest
from unittest.mock import patch

from test_codex_turn_prompts import prompt, row, start
from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
from sessions import codex


class CodexResponseDirectory(unittest.TestCase):
    def pick(self, *records):
        body = "\n".join(map(json.dumps, records)).encode("utf-8")
        with patch("builtins.open", side_effect=lambda *_: io.BytesIO(body)), \
             patch("os.path.getsize", return_value=len(body)):
            item = codex("fixture.jsonl")
        return item["prompt"], item["cwd"]

    def test_only_the_still_open_request_turn_can_supply_a_late_directory(self):
        meta = row("session_meta")
        request = row("response_item", type="message", role="user", content=[{"text": "First request"}])
        same = row("turn_context", turn_id="a", cwd="/project")
        other = row("turn_context", turn_id="b", cwd="/other")
        complete = row("event_msg", type="task_complete", turn_id="a")
        earlier = row("event_msg", type="task_complete", turn_id="old")
        for records, expected in [
            ([meta, start("a"), request, same], "/project"),
            ([meta, start("a"), request, earlier, same], "/project"),
            ([meta, start("a"), request, other, same], "/project"),
            ([meta, start("a"), request, other], None),
            ([meta, start("a"), request, complete, same], None),
            ([meta, start("a"), request, start("b"), other], None),
            ([meta, request, same], None),
        ]:
            with self.subTest(records=records):
                self.assertEqual(self.pick(*records), ("First request", expected))

    def test_explicit_prompt_and_session_directory_keep_precedence(self):
        request = row("response_item", type="message", role="user", content=[{"text": "Response copy"}])
        other = row("turn_context", turn_id="b", cwd="/other")
        self.assertEqual(self.pick(row("session_meta"), start("a"), request,
                                   start("b"), other, prompt("Explicit request")),
                         ("Explicit request", "/other"))
        self.assertEqual(self.pick(row("session_meta", cwd="/session"), start("a"), request, other),
                         ("Response copy", "/session"))

    def test_prior_turn_cwd_does_not_follow_the_first_visible_request(self):
        meta = row("session_meta")
        old = row("turn_context", turn_id="old", cwd="/previous")
        here = row("turn_context", turn_id="current", cwd="/current")
        done = row("event_msg", type="task_complete", turn_id="old")
        prefix = [meta, start("old"), old, done, start("current")]
        requests = [prompt("First request"), row("response_item", type="message",
                    role="user", content=[{"text": "First request"}])]
        for request in requests:
            for suffix, expected in [
                ([here, request], "/current"), ([request, here], "/current"),
                ([request], None), ([here, old, request], "/current"),
                ([old, request, here], "/current"), ([old, request], None),
            ]:
                with self.subTest(request=request, suffix=suffix):
                    self.assertEqual(self.pick(*prefix, *suffix), ("First request", expected))
