"""The session picker displays a bounded prompt without a full words list."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


def pick(tmp, prompts, *, trace=False):
    home = Path(tmp)
    sessions = home / "sessions" / "2026" / "01" / "01"
    sessions.mkdir(parents=True, exist_ok=True)
    for i, prompt in enumerate(prompts):
        records = [
            {"type": "session_meta", "payload": {"cwd": "/example"}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": prompt}},
            {"type": "event_msg", "payload": {"type": "task_complete"}},
        ]
        (sessions / f"rollout-{i:04d}.jsonl").write_text(
            "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
            encoding="utf-8")
    if trace:
        entry = ("import sys,tracemalloc;import sessions;"
                 "tracemalloc.start();sessions.main();"
                 "print(tracemalloc.get_traced_memory()[1],file=sys.stderr)")
        args = ["-c", entry]
    else:
        args = [str(SCRIPTS / "sessions.py")]
    return subprocess.run(
        [sys.executable, *args, "--agent", "codex", "--json", "--limit", str(len(prompts))],
        env={**os.environ, "HOME": str(home), "CODEX_HOME": str(home), "PYTHONPATH": str(SCRIPTS)},
        capture_output=True, text=True, check=True)


class PromptPeak(unittest.TestCase):
    def test_projection_matches_unicode_whitespace_and_checks_hidden_suffix(self):
        prompts = ["word" + sep + ("word" + sep) * n + "end"
                   for sep in (" ", "\n", "\r\n", "\x1c", "\x85", "\u2028", "\u2003", "\u3000")
                   for n in (0, 14, 15, 16, 80)]
        prompts += [" \t" + "a" * 79 + " next", "a" * 80 + " next", "界" * 100,
                    "a" * 75 + "\u200b" + "abcde", "prefix " * 20 + "person@example.invalid"]
        with tempfile.TemporaryDirectory() as tmp:
            rows = json.loads(pick(tmp, prompts).stdout)
        found = {int(Path(row["path"]).stem.split("-")[1]): row["prompt"] for row in rows}
        expected = {i: ("[hidden]" if i == len(prompts)-1 else " ".join(text.split())[:80])
                    for i, text in enumerate(prompts)}
        self.assertEqual(found, expected)

    def test_actual_picker_large_prompt_peak(self):
        prompt = "alpha " * 250_000 + "end"
        with tempfile.TemporaryDirectory() as tmp:
            result = pick(tmp, [prompt], trace=True)
        self.assertEqual(json.loads(result.stdout)[0]["prompt"], " ".join(prompt.split())[:80])
        peak = int(result.stderr.strip())
        print("picker peak bytes:", peak)
        self.assertLess(peak, 9_000_000)


if __name__ == "__main__":
    unittest.main()
