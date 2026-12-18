"""Codex outputs may arrive after a second tool invocation has started."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class CallOutputs(unittest.TestCase):
    def replay(self, calls, outputs):
        template = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        start = next(i for i, row in enumerate(template) if row["payload"].get("call_id") == "c1")
        usage = template[start + 1]
        rows = template[:start]
        for kind, name, call_id in calls:
            payload = {"type": kind, "name": name}
            if call_id is not None:
                payload["call_id"] = call_id
            rows.extend([{**template[start], "payload": payload}, usage])
        for kind, call_id, content in outputs:
            payload = {"type": kind + "_output", "output": content}
            if call_id is not None:
                payload["call_id"] = call_id
            rows.append({**template[start], "payload": payload})
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "replay.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, data, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            observed = [call for step in data["steps"] for call in step["calls"]]
            self.assertEqual([c["tool"] for c in observed], [name for _, name, _ in calls])
            return [call.get("truncated_from_tokens") for call in observed]

    def test_parallel_call_ids_keep_their_own_counts(self):
        calls = [("custom_tool_call", "exec", "a"), ("function_call", "exec_command", "b")]
        outputs = [("custom_tool_call", "a", [{"text": "original token count: 121"}]),
                   ("function_call", "b", "original token count: 245")]
        for order in (outputs, outputs[::-1]):
            with self.subTest(order=order):
                self.assertEqual(self.replay(calls, order), [121, 245])

    def test_unknown_output_does_not_belong_to_the_latest_call(self):
        self.assertEqual(self.replay([("function_call", "exec_command", "a")],
                                     [("function_call", "other", "original token count: 140")]), [None])

    def test_single_call_uses_an_unambiguous_fallback(self):
        for call_id, output_id in ((None, None), ("a", None), ("a", "a")):
            with self.subTest(call_id=call_id, output_id=output_id):
                self.assertEqual(self.replay([("function_call", "exec_command", call_id)],
                                             [("function_call", output_id, "original token count: 100")]), [100])

    def test_idless_output_is_ambiguous_with_two_pending_calls(self):
        calls = [("function_call", "exec_command", "a"), ("function_call", "exec_command", "b")]
        outputs = [("function_call", None, "original token count: 121"), ("function_call", "b", "ok")]
        self.assertEqual(self.replay(calls, outputs), [None, None])
