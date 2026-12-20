"""Exercise the real entry point and a persistent SQLite file, offline."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.db = Path(scratch.name) / "scout test.sqlite3"

    def cli(self, *args, expected=0):
        proc = subprocess.run(
            [sys.executable, "-m", "bobby", *args, "--db", str(self.db)],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, expected, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def test_reopen_db_and_select_rounds(self):
        for _ in range(2):
            self.cli("ingest", "fixtures/synthetic_mirage.json")
        result = json.loads(self.cli("scout", "--json", "--map", "de_mirage",
                                     "--round", "1", "--round", "2").stdout)
        self.assertEqual(result["eligible_rounds"], 2)
        self.assertEqual(result["observed_rounds"], 2)
        self.assertEqual(result["observed_then_plant"], 1)
        text = self.cli("scout", "--side", "t", "--site", "b").stdout
        for snippet in ("2 of 3", "1 of 2", "1 unknown", "1700-2100", "3200"):
            self.assertIn(snippet, text)

    def test_scout_never_creates_a_missing_database(self):
        failure = self.cli("scout", expected=1)
        self.assertTrue(failure.stderr.strip())
        self.assertFalse(self.db.exists())

    def test_corrupt_zip_is_actionable_and_preserves_existing_data(self):
        self.cli("ingest", "fixtures/synthetic_mirage.json")
        bad = self.db.with_suffix(".zip")
        bad.write_bytes(b"not a zip")
        failure = self.cli("ingest", str(bad), expected=1)
        self.assertTrue(failure.stderr.strip())
        self.assertEqual(json.loads(self.cli("scout", "--json").stdout)["eligible_rounds"], 4)
