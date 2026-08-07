import json
import shutil
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import sys
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))  # so test_sources fixtures are importable

from neofetch import main
from test_sources import GITHUB_OK, ITUNES_OK, opener_for

NOW = datetime(2026, 8, 7, tzinfo=timezone.utc)
OPENER = opener_for({"itunes.apple.com": ITUNES_OK, "api.github.com": GITHUB_OK})

SEED_README = """# x

<!--NEOFETCH:START-->
<!--NEOFETCH:END-->

footer
"""


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copy(ROOT / "profile.toml", self.root / "profile.toml")
        (self.root / "README.md").write_text(SEED_README, encoding="utf-8")
        self.addCleanup(self._tmp.cleanup)

    def run_main(self, argv=None):
        return main(argv or [], root=self.root, now=NOW, opener=OPENER)

    def readme(self):
        return (self.root / "README.md").read_text(encoding="utf-8")

    def test_writes_block_and_state(self):
        self.assertEqual(self.run_main(), 0)
        self.assertIn("milesc-bot@github", self.readme())
        self.assertIn("PonderFit — class discovery", self.readme())
        self.assertTrue((self.root / "state.json").exists())

    def test_preserves_surrounding_readme_text(self):
        self.run_main()
        self.assertIn("# x", self.readme())
        self.assertIn("footer", self.readme())

    def test_is_idempotent_and_reports_no_change(self):
        self.run_main()
        first = self.readme()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.readme(), first)

    def test_check_exits_nonzero_when_out_of_date(self):
        self.assertEqual(self.run_main(["--check"]), 1)
        self.assertEqual(self.readme(), SEED_README)

    def test_check_exits_zero_when_current(self):
        self.run_main()
        self.assertEqual(self.run_main(["--check"]), 0)

    def test_check_never_writes_state(self):
        self.run_main(["--check"])
        self.assertFalse((self.root / "state.json").exists())

    def test_every_published_line_is_within_66_chars(self):
        self.run_main()
        block = self.readme().split("```text\n")[1].split("\n```")[0]
        for line in block.split("\n"):
            self.assertLessEqual(len(line), 66, repr(line))

    def test_matches_golden_file(self):
        self.run_main()
        block = self.readme().split("```text\n")[1].split("\n```")[0]
        golden = (ROOT / "tests" / "golden" / "block.txt").read_text(encoding="utf-8")
        self.assertEqual(block, golden.rstrip("\n"))

    def test_missing_markers_leave_readme_untouched(self):
        (self.root / "README.md").write_text("no markers here\n", encoding="utf-8")
        with self.assertRaises(Exception):
            self.run_main()
        self.assertEqual(self.readme(), "no markers here\n")


if __name__ == "__main__":
    unittest.main()
