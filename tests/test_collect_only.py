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

    def test_pytest_information_does_not_verify_an_edit(self):
        for cmd in ("pytest --help", "python3 -m pytest -h", "pytest --version",
                    "pytest --fixtures", "pytest --markers"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        self.assertEqual(
            review({"edit": True}, {"pytest -- --help": 0})["state"], "test"
        )

    def test_unittest_help_does_not_verify_an_edit(self):
        for cmd in ("python -m unittest --help", "python3 -m unittest discover -h",
                    "cd src && /usr/bin/python3 -m unittest '--help'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("python3 -m unittest discover -s tests",
                    "python -m unittest -k=--help"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_cargo_compile_only_does_not_verify_an_edit(self):
        for cmd in ("cargo test --no-run", "cargo test --all-features --no-run",
                    "cd src && /usr/bin/cargo test '--no-run'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("cargo test --lib", "cargo test -- --skip=no-run"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_cargo_runner_help_does_not_verify_an_edit(self):
        for cmd in ("cargo test --help", "cargo test -h",
                    "cd src && /usr/bin/cargo test '--help'",
                    "cargo nextest run --help", "cargo nextest r -h",
                    "cargo nextest run --no-run", "cargo nextest r '--no-run'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("cargo test --lib", "cargo test -- --skip=--help",
                    "cargo test -- --ignored", "cargo nextest run -p parser",
                    "cargo nextest r --filter-expr 'test(--help)'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_libtest_information_only_does_not_verify_an_edit(self):
        for cmd in ("cargo test -- --list", "cargo test --lib -- --list --format terse",
                    "cargo test -- --help", "cargo test -- '-h'",
                    "cargo test -- --skip ignored --list"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("cargo test -- --skip --list", "cargo test -- --skip=--list",
                    "cargo test -- --skip --help", "cargo test -- -- --list",
                    "cargo test -- -- --help", "cargo test -- --ignored"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_go_compile_only_does_not_verify_an_edit(self):
        for cmd in ("go test -c", "go test ./... -c",
                    "go test -c=true", "go test --c",
                    "go test -v -c -o /tmp/example.test",
                    "go test -c=false -c"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("go test ./...", "go test -c=false",
                    "go test -c -c=false", "go test -run -c",
                    "go test -skip=-c", "go test -args -c",
                    "go test -args -test.run=-c"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_go_list_only_does_not_verify_an_edit(self):
        for cmd in ("go test -list .", "go test ./... -list=Test",
                    "go test -test.list=Test", "go test --list Test",
                    "go test -args -test.list=Test", "go test -list '' -list .",
                    "go test -list -c"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("go test -list ''", "go test -list . -list=",
                    "go test -run -list", "go test -run=-list",
                    "go test -args -test.run=-list",
                    "go test -args -test.list=. -test.list="):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_go_help_does_not_verify_an_edit(self):
        for cmd in ("go test -args -h", "go test -args --help",
                    "go test -args -help", "go test -args --h",
                    "go test -h", "go test --help", "go test -help",
                    "go test -args -test.run . -help"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("go test -run -help", "go test -args -test.run=-help",
                    "go test -args -test.run -h",
                    "go test -args positional -help", "go test -args -- -help"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_npm_information_does_not_verify_an_edit(self):
        for cmd in ("npm test --help", "npm test -h", "npm run test --version",
                    "npm test -v", "npm test --usage", "npm test --versions",
                    "npm test '-?'", "npm test --help=true"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")
        for cmd in ("npm test -- --help", "npm test -- -v",
                    "npm test --help=false", "npm test --version=false",
                    "npm test --help --help=false", "npm test --prefix --help"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_direct_javascript_collection_does_not_verify_an_edit(self):
        for cmd in ("playwright test --list", "cd src && /usr/bin/playwright test '--list'",
                    "jest --listTests", "cd src && /usr/bin/jest '--listTests'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")

    def test_direct_javascript_execution_controls_still_count(self):
        for cmd in ("playwright test", "playwright test --grep=--list",
                    "playwright test -- --list", "jest", "jest --listTests=false",
                    "jest -- --listTests", "jest -t 'mentions --listTests'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")
