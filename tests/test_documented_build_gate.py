"""The published shell recipe must not turn failed validation into a successful build."""
import os
from pathlib import Path
import re
import subprocess
import unittest


SKILL = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/SKILL.md"


class DocumentedBuildGate(unittest.TestCase):
    def test_check_and_build_exit_contract(self):
        blocks = re.findall(r"^```sh\n(.*?)^```$", SKILL.read_text(encoding="utf-8"),
                            re.MULTILINE | re.DOTALL)
        recipes = [block for block in blocks if "<skill>/scripts/check.py" in block]
        self.assertEqual(len(recipes), 1)
        # Supply controlled command statuses to the exact POSIX sh recipe.
        # No session, installed plugin, or output files are needed.
        sh = """python3() {
  case "$1" in
    skill/scripts/check.py) echo check; return "$CHECK_RC";;
    skill/scripts/build.py) echo build; return "$BUILD_RC";;
    *) return 127;;
  esac
}
""" + recipes[0].replace("<skill>", "skill")
        for check, build, code, calls in [(1, 0, 1, ["check"]),
                                           (0, 0, 0, ["check", "build"]),
                                           (0, 2, 2, ["check", "build"])]:
            with self.subTest(check=check, build=build):
                result = subprocess.run(["sh", "-c", sh], capture_output=True, text=True,
                                        env={**os.environ, "CHECK_RC": str(check), "BUILD_RC": str(build)})
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout.splitlines(), calls)
