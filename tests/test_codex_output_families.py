"""Codex output envelopes identify which family of invocation produced them."""
import sys
import unittest

from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


def row(kind, **fields):
    return {"type": kind, "timestamp": "2026-01-01T00:00:00Z", "payload": fields}


def invoke(kind, identity):
    return row("response_item", type=kind, name="sample", call_id=identity)


def result(kind, count, identity=None):
    fields = {"call_id": identity} if identity is not None else {}
    return row("response_item", type=kind + "_output", output=f"original token count: {count}", **fields)


def recorded(*items):
    rows = [row("session_meta"), *items, row("token_usage_record", usage={
        "input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 3, "reasoning_output_tokens": 0})]
    parsed = extract.parse_codex(rows, extract.Redactor("/fixture/repo", "/fixture/home"))
    return [call.get("truncated_from_tokens") for call in parsed["steps"][0]["calls"]]


class OutputFamilies(unittest.TestCase):
    def test_wrong_output_family_cannot_consume_the_only_invocation(self):
        for called, other in (("function_call", "custom_tool_call"), ("custom_tool_call", "function_call")):
            for wrong_id in (None, "known"):
                with self.subTest(called=called, wrong_id=wrong_id):
                    self.assertEqual(recorded(invoke(called, "known"), result(other, 111, wrong_id),
                                              result(called, 222, "known")), [222])

    def test_separate_idless_outputs_can_match_one_call_of_each_family(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                outputs = [result("function_call", 31), result("custom_tool_call", 52)]
                self.assertEqual(recorded(invoke("function_call", "f"), invoke("custom_tool_call", "c"),
                                          *(outputs[::-1] if reverse else outputs)), [31, 52])

    def test_same_family_ambiguity_is_not_resolved_by_another_family(self):
        self.assertEqual(recorded(invoke("function_call", "f1"), invoke("function_call", "f2"),
                                  invoke("custom_tool_call", "c"), result("function_call", 17),
                                  result("custom_tool_call", 23), result("function_call", 29, "f2")),
                         [None, 29, 23])
