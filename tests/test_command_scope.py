"""Working directory evidence distinguishes otherwise identical Codex test commands."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import extract
from test_recap import build


class CommandScope(unittest.TestCase):
    def replay(self, runs):
        rows = []

        def row(kind, **payload):
            rows.append({"timestamp": f"2026-01-01T00:00:{len(rows):02d}Z", "type": kind, "payload": payload})

        row("session_meta", originator="codex-tui")
        row("event_msg", type="task_started", turn_id="demo")
        for i, (directory, code) in enumerate(runs):
            ident = f"command-{i}"
            row("response_item", type="function_call", name="exec_command", call_id=ident)
            item = {"type": "CommandExecution", "id": ident, "parsed_cmd": [{"type": "unknown", "cmd": "pytest"}],
                    "exit_code": code}
            if directory is not None:
                item["cwd"] = directory
            row("event_msg", type="item_completed", item=item)
            row("token_usage_record", turn_id="demo", usage={
                "input_tokens": 30, "cached_input_tokens": 0, "output_tokens": 2, "reasoning_output_tokens": 0})
        row("event_msg", type="task_complete", turn_id="demo")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "commands.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            status, data, out = extract(path, tmp)
            self.assertEqual(status.returncode, 0, status.stderr)
            self.assertNotIn("checkout-canary", out.read_text(encoding="utf-8"))
            return build.test_recap(data)

    def test_identical_text_in_another_directory_is_not_a_rerun(self):
        api, web = "file:///checkout-canary/api", "file:///checkout-canary/web"
        recap = self.replay([(api, 1), (web, 0)])
        self.assertEqual(recap["state"], "different")
        self.assertEqual(recap["points"][-1], {"step": 2, "role": "different", "code": 0})

    def test_only_matching_directories_supply_prior_success_and_retry(self):
        api, web = "/checkout-canary/api", "/checkout-canary/web"
        recap = self.replay([(api, 0), (web, 0), (api, 1), (api, 0), (web, 0)])
        self.assertEqual([(p["step"], p["role"]) for p in recap["points"]],
                         [(1, "earlier"), (3, "failed"), (4, "repeat")])

    def test_missing_scope_does_not_confirm_a_known_scope(self):
        for missing in (None, " ", {}):
            for scopes in ((missing, "file:///checkout-canary/api"), ("file:///checkout-canary/api", missing)):
                with self.subTest(scopes=scopes):
                    self.assertEqual(self.replay([(scopes[0], 1), (scopes[1], 0)])["state"], "different")

    def test_old_logs_without_directories_keep_text_matching(self):
        self.assertEqual(self.replay([(None, 1), (None, 0)])["state"], "repeat")
