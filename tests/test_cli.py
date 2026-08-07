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


def _raising_opener(request, timeout=None):
    """Fails the test if --offline ever reaches the network layer."""
    raise AssertionError(f"network call attempted: {request.full_url}")


CACHED_STATE = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}


class OfflineCliTest(unittest.TestCase):
    """--offline must never touch the network, must fail clearly on a
    missing/incomplete cache instead of falling back to a fetch, and must
    compose with --check for the CI invocation `--check --offline`."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copy(ROOT / "profile.toml", self.root / "profile.toml")
        (self.root / "README.md").write_text(SEED_README, encoding="utf-8")
        self.addCleanup(self._tmp.cleanup)

    def write_state(self, state=CACHED_STATE):
        (self.root / "state.json").write_text(json.dumps(state), encoding="utf-8")

    def run_main(self, argv, opener=_raising_opener):
        return main(argv, root=self.root, now=NOW, opener=opener)

    def readme(self):
        return (self.root / "README.md").read_text(encoding="utf-8")

    def test_offline_makes_no_network_call(self):
        # opener=_raising_opener (the default here): if --offline reached
        # the network in any way, this call would raise instead of
        # returning 0.
        self.write_state()
        self.assertEqual(self.run_main(["--offline"]), 0)
        self.assertIn("milesc-bot@github", self.readme())

    def test_offline_check_makes_no_network_call(self):
        self.write_state()
        self.run_main(["--offline"])
        self.assertEqual(self.run_main(["--check", "--offline"]), 0)

    def test_offline_errors_when_state_json_missing(self):
        rc = self.run_main(["--offline"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.readme(), SEED_README)  # untouched, no placeholder written

    def test_offline_errors_when_state_json_lacks_a_source(self):
        self.write_state({"itunes": ITUNES_OK["results"][0]})  # github missing
        rc = self.run_main(["--offline"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.readme(), SEED_README)

    def test_offline_check_fails_clearly_rather_than_fetching(self):
        # No state.json and --check together: still a clean non-zero exit,
        # never a fallback fetch attempt (the raising opener would catch that).
        rc = self.run_main(["--check", "--offline"])
        self.assertEqual(rc, 1)

    def test_offline_agrees_with_the_committed_readme(self):
        # Exercise the real repo's committed README.md + state.json (not the
        # synthetic fixtures above) with the exact CI invocation, proving
        # --check --offline is satisfied by what's already checked in.
        shutil.copy(ROOT / "state.json", self.root / "state.json")
        (self.root / "README.md").write_text(
            (ROOT / "README.md").read_text(encoding="utf-8"), encoding="utf-8"
        )
        self.assertEqual(self.run_main(["--check", "--offline"]), 0)

    def test_offline_without_check_writes_state_back_unchanged(self):
        self.write_state()
        self.run_main(["--offline"])
        written = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(written, CACHED_STATE)


if __name__ == "__main__":
    unittest.main()
