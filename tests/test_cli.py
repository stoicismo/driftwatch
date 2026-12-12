import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from driftwatch.cli import main


def run_cli(argv):
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def test_check_with_invalid_url(self):
        code, _, err = run_cli(["check", "ftp://example.com/x"])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_run_with_missing_config(self):
        code, _, err = run_cli(["run", "missing-watches.toml"])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_history_missing_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_cli(
                ["history", "--db", str(Path(tmp) / "missing.sqlite3")]
            )
            self.assertEqual(code, 2)
            self.assertIn("not found", err)

    def test_history_and_show_on_seeded_db(self):
        from driftwatch.store import Store
        from driftwatch.models import Validators, Watch

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "state.sqlite3")
            store = Store(db)
            watch = Watch(url="https://example.test/news", name="News")
            store.upsert_watch(watch)
            store.record(
                watch, outcome="new", validators=Validators(),
                content_hash="a" * 64, text="Version one\n",
            )
            store.record(
                watch, outcome="changed", validators=Validators(),
                content_hash="b" * 64, text="Version two\n",
            )
            store.close()

            code, out, _ = run_cli(["history", "--db", db])
            self.assertEqual(code, 0)
            self.assertIn("changed", out)

            code, out, _ = run_cli(
                ["history", "--db", db, "--json"]
            )
            self.assertEqual(code, 0)
            self.assertEqual(len(json.loads(out)), 2)

            code, out, _ = run_cli(
                ["show", "--db", db, "https://example.test/news"]
            )
            self.assertEqual(code, 0)
            self.assertIn("+Version two", out)


if __name__ == "__main__":
    unittest.main()
