"""Synthetic regression for redacted commands that look identical in an offline recap."""
import json
import unittest

import sys

from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import build
    import extract
finally:
    sys.path.pop(0)

WORDS = ("caseAlpha", "caseBravo")

def codex(r, filters):
    rows = []
    def row(kind, **payload):
        rows.append({"timestamp": f"2001-01-01T00:00:{len(rows):02d}Z",
                     "type": kind, "payload": payload})
    row("session_meta", originator="codex-tui")
    row("event_msg", type="task_started", turn_id="one")
    for i, (f, code, wd) in enumerate(filters):
        ident = f"command-{i}"
        row("response_item", type="function_call", name="exec_command", call_id=ident)
        row("event_msg", type="item_completed", item={
            "type":"CommandExecution", "id":ident,
            "parsed_cmd":[{"type":"unknown","cmd":"pytest -k "+f}],
            "cwd":wd,"exit_code":code})
        row("token_usage_record", turn_id="one", usage={
            "input_tokens":32,"cached_input_tokens":0,"output_tokens":2,"reasoning_output_tokens":0})
    row("event_msg", type="task_complete", turn_id="one")
    return extract.finish(extract.parse_codex(rows, r))

def claude(r, filters):
    steps = []
    for i, (f, code, wd) in enumerate(filters):
        call = extract.claude_tool(r, {"name":"Bash","input":{"command":"pytest -k "+f}},
                                  {"content":"done","is_error":bool(code)}, {})
        steps.append({"step":i+1,"calls":[call]})
    return {"steps":steps}

class RedactedCommandEvidence(unittest.TestCase):
    def test_both_exporters(self):
        a,b=WORDS
        cases = [
          ("different-redactions",[(a,1,"/one"),(b,0,"/one")],"different"),
          ("ambiguous-rerun",[(a,1,"/one"),(a,0,"/one")],"different"),
          ("ordinary-different",[("visibleA",1,"/one"),("visibleB",0,"/one")],"different"),
          ("ordinary-repeat",[("visible",1,"/one"),("visible",0,"/one")],"repeat"),
        ]
        for provider in (codex,claude):
            for label, rows, want in cases:
                with self.subTest(provider=provider.__name__,case=label):
                    data=provider(extract.Redactor("/repo","/fictional/home",WORDS),rows)
                    output=json.dumps(data,ensure_ascii=False)
                    self.assertNotIn(a,output)
                    self.assertNotIn(b,output)
                    for step,(f,_,_) in zip(data["steps"],rows):
                        command=step["calls"][0]["commands"][0]
                        self.assertNotIn("cmd_id",command)
                        self.assertEqual(command.get("cmd_redacted",False), f in WORDS)
                    actual=build.test_recap(data)
                    self.assertEqual(actual["state"],want)
    def test_redaction_without_visible_placeholder_is_not_a_match(self):
        for provider in (codex, claude):
            with self.subTest(provider=provider.__name__):
                data = provider(extract.Redactor("/repo", "/fictional/home"), [
                    ("file:///tmp/test.py", 1, "/one"),
                    ("/tmp/test.py", 0, "/one"),
                ])
                first, second = [step["calls"][0]["commands"][0] for step in data["steps"]]
                self.assertEqual(first["cmd"], second["cmd"])
                self.assertIs(first["cmd_redacted"], True)
                self.assertNotIn("cmd_redacted", second)
                self.assertEqual(build.test_recap(data)["state"], "different")

    def test_legacy_redactions_and_injected_identity_ids_are_not_matches(self):
        # A legacy or imported run has no trustworthy equality metadata for
        # sanitized text. An arbitrary identifier must never certify a retry.
        for cmd in ("pytest -k <redacted>", "pytest /repo/test.py", "pytest ~/test.py",
                    "pytest -k <user>", "pytest -k '<signing identity>'"):
            with self.subTest(cmd=cmd):
                rows=[{"step": n, "calls": [{"edits": [], "commands": [
                    {"cmd": cmd, "exit_code": 2-n, "cmd_id": 42}]}]}
                    for n in (1,2)]
                self.assertEqual(build.test_recap({"steps":rows})["state"], "different")
        # A relative filename that merely starts with the same letters is
        # ordinary text; an injected opaque ID is neither needed nor trusted.
        for cmd in ("pytest tests/report.py", "pytest tests/repo/test.py"):
            rows=[{"step": n, "calls": [{"edits": [], "commands": [
                {"cmd": cmd, "exit_code": 2-n}]}]} for n in (1,2)]
            self.assertEqual(build.test_recap({"steps":rows})["state"], "repeat")

        # Also forbid matching with a marker even if the displayed text is
        # otherwise ordinary (not all redactions insert angle-bracket tokens).
        rows=[{"step": n, "calls": [{"edits": [], "commands": [
            {"cmd": "pytest /tmp/test.py", "exit_code": 2-n, "cmd_id": 42,
             "cmd_redacted": n == 1}]}]} for n in (1,2)]
        self.assertEqual(build.test_recap({"steps":rows})["state"], "different")

    def test_recorded_directory_still_matters(self):
        a=WORDS[0]
        data=codex(extract.Redactor("/repo","/fictional/home",WORDS),[(a,1,"/one"),(a,0,"/two")])
        self.assertEqual(build.test_recap(data)["state"],"different")
