import unittest

from test_recap import review


class CollectionEvidenceTests(unittest.TestCase):
    def test_pytest_collection_does_not_verify_an_edit(self):
        for cmd in ('pytest --collect-only', 'python3 -m pytest --co tests',
                    "cd src && PYTHONPATH=. /usr/bin/pytest '--collectonly'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")

    def test_executions_with_flag_like_positional_text_still_count(self):
        for cmd in ('pytest -q tests', "pytest -k 'mentions --collect-only'",
                    "pytest -- --collect-only", "python -m unittest -q"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")
