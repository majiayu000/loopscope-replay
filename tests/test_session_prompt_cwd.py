"""The first request may precede the opening Codex turn's directory record."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_codex_turn_prompts import prompt, row, start
from test_pipeline import SCRIPTS


class SessionPromptCwd(unittest.TestCase):
    def test_filter_recovers_the_request_turn_directory_without_borrowing_a_later_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "sessions/2026/01/01"
            logs.mkdir(parents=True)
            wanted = str(Path(tmp) / "project")
            context = row("turn_context", turn_id="a", cwd=wanted)
            first = prompt("Review the example")
            common = [row("session_meta"), start("a"), first]
            cases = {
                "same": [*common, context],
                "explicit": [row("session_meta"), {**first, "payload": {**first["payload"], "turn_id": "a"}},
                             context],
                "delayed": [*common, row("event_msg", type="task_complete", turn_id="old"),
                            prompt("Duplicate first request", False), context],
                "anonymous": [row("session_meta"), first, context],
                "past-budget": [*common, *([row("annotation")] * 400), context],
                "missing": common,
                "unrelated": [*common, row("turn_context", turn_id="old", cwd=wanted)],
                "later": [*common, start("b"), row("turn_context", turn_id="b", cwd=wanted)],
                "closed": [*common, row("event_msg", type="task_complete", turn_id="a"), context],
                "session": [row("session_meta", cwd=wanted), start("a"), first,
                            row("turn_context", turn_id="a", cwd=str(Path(tmp) / "other"))],
            }
            for name, rows in cases.items():
                (logs / f"rollout-{name}.jsonl").write_text(
                    "\n".join(map(json.dumps, rows)), encoding="utf-8")

            def listed(*args):
                result = subprocess.run(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json", *args],
                    env={**os.environ, "HOME": tmp, "CODEX_HOME": tmp}, check=True,
                    capture_output=True, text=True)
                return {Path(entry["path"]).stem.removeprefix("rollout-"): (entry["cwd"], entry["prompt"])
                        for entry in json.loads(result.stdout)}

            matches = {"same", "explicit", "delayed", "session"}
            expected = {name: (wanted if name in matches else None, "Review the example")
                        for name in cases}
            self.assertEqual(listed(), expected)
            self.assertEqual(listed("--cwd", wanted), {k: expected[k] for k in matches})
