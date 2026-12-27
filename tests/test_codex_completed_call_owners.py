"""Parallel Codex actions keep their evidence with the model call that issued them."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_codex_turn_prompts import row, start, usage
from test_pipeline import article, extract, run


def invoke(tool, identity):
    return row("response_item", type="function_call", name=tool, call_id=identity)


def complete(kind, **fields):
    return row("event_msg", type="item_completed", item={"type": kind, **fields})


def command(text, code, **fields):
    return complete("CommandExecution", command=[text], exit_code=code, **fields)


class CodexCompletedCallOwners(unittest.TestCase):
    def export(self, *events, render=False):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.jsonl"
            path.write_text("\n".join(map(json.dumps, [row("session_meta"), start("a"), *events])),
                            encoding="utf-8")
            result, report, output = extract(path, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            if render:
                story, page = Path(tmp) / "article.json", Path(tmp) / "index.html"
                story.write_text(json.dumps(article(phases=[], steps={
                    "1": {"title": "Check"}, "2": {"title": "Edit"}})), encoding="utf-8")
                result = run("build.py", output, story, "-o", page)
                self.assertEqual(result.returncode, 0, result.stderr)
                recap = json.loads(re.search(r"const recap = (.+);", page.read_text(encoding="utf-8"))[1])
                return report, recap
            return report

    def test_delayed_completion_follows_call_id_across_steps_and_tool_output(self):
        report, recap = self.export(
            invoke("exec_command", "check"), usage("a"),
            invoke("apply_patch", "patch"),
            row("response_item", type="function_call_output", call_id="check", output="original token count: 42"),
            command("pytest", 1, id="check", aggregated_output="fixture failure"),
            complete("FileChange", id="patch", status="completed",
                     changes={"parser.py": {"type": "add", "content": "fixed\n"}}),
            usage("a"), render=True)
        check, patch = (step["calls"][0] for step in report["steps"])
        self.assertEqual([(c["cmd"], c["exit_code"], c["output"]) for c in check["commands"]],
                         [("pytest", 1, "fixture failure")])
        self.assertEqual(check["truncated_from_tokens"], 42)
        self.assertEqual((check["edits"], patch["commands"]), ([], []))
        self.assertEqual([e["path"] for e in patch["edits"]], ["parser.py"])
        self.assertEqual([(p["step"], p["role"]) for p in recap["points"]], [(1, "failed"), (2, "edit")])
        self.assertEqual(recap["state"], "unverified")

    def test_out_of_order_patch_outcomes_do_not_move_to_another_call(self):
        report = self.export(
            invoke("apply_patch", "first"), invoke("apply_patch", "second"),
            complete("FileChange", id="second", status="completed",
                     changes={"kept.txt": {"type": "add", "content": "saved\n"}}),
            complete("FileChange", id="first", status="declined"), usage("a"))
        first, second = report["steps"][0]["calls"]
        self.assertIn({"type": "FileChange (declined)"}, first["other"])
        self.assertNotIn({"type": "FileChange (declined)"}, second["other"])
        self.assertEqual([e["path"] for e in second["edits"]], ["kept.txt"])
        self.assertEqual(report["derived"]["files_edited"], 1)

    def test_unmapped_inner_ids_and_legacy_items_keep_enclosing_call(self):
        for identity in ({}, {"id": "inner-tool"}, {"id": []}):
            with self.subTest(identity=identity):
                report = self.export(invoke("exec", "wrapper"),
                                     command("echo ok", 0, **identity), usage("a"))
                call, = report["steps"][0]["calls"]
                self.assertEqual((call["tool"], call["commands"][0]["cmd"]), ("exec", "echo ok"))
