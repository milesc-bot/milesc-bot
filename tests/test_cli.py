import io
import json
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
        self.assertTrue((self.root / "state.json").exists())

    def test_written_block_has_facts_substituted(self):
        # Assert a fact reached the page, not a specific tagline: curated copy in
        # profile.toml changes with positioning, but a live value must always
        # replace its placeholder or the block would publish literal braces.
        self.run_main()
        readme = self.readme()
        self.assertIn(ITUNES_OK["results"][0]["version"], readme)
        self.assertNotIn("{", readme.split("```text")[1].split("```")[0])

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
        #
        # Deliberately the REAL clock, not the frozen module-level NOW. The
        # committed README is live-updating: the weekly cron regenerates and
        # re-commits it, so its month-precision durations advance on their
        # own (Uptime rolls 9 -> 10 months on 2026-08-23). Comparing a
        # freshly-committed README against a render frozen at 2026-08-07
        # would fail on every push and every PR from that date onward, with
        # no self-healing path short of a human editing a literal in this
        # file. With a live clock the test instead inherits CI's own
        # already-accepted behaviour: it may disagree for the few days
        # between a rollover and the next Monday cron commit, then heals
        # itself when that commit lands.
        shutil.copy(ROOT / "state.json", self.root / "state.json")
        (self.root / "README.md").write_text(
            (ROOT / "README.md").read_text(encoding="utf-8"), encoding="utf-8"
        )
        rc = main(
            ["--check", "--offline"],
            root=self.root,
            now=datetime.now(timezone.utc),
            opener=_raising_opener,
        )
        self.assertEqual(
            rc,
            0,
            "committed README.md disagrees with a live render of committed "
            "state.json. If a month-precision duration just rolled over, the "
            "weekly neofetch cron will re-commit and clear this; otherwise "
            "run scripts/neofetch.py and commit the result.",
        )

    def test_offline_without_check_writes_state_back_unchanged(self):
        self.write_state()
        self.run_main(["--offline"])
        written = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(written, CACHED_STATE)


# Run in a real subprocess so the assertion is about the process exit code,
# exactly as CI and the weekly cron would see it -- not about an exception
# object. Mirrors the `raise SystemExit(main())` entry point in neofetch.py.
_DRIFT_DRIVER = """\
import copy, sys
sys.path.insert(0, {scripts!r})
sys.path.insert(0, {tests!r})
from datetime import datetime, timezone
from pathlib import Path
from neofetch import main
from test_sources import GITHUB_OK, ITUNES_OK, opener_for

drifted = copy.deepcopy(ITUNES_OK)
del drifted["results"][0]["trackName"]  # Apple renames or drops a field
opener = opener_for({{"itunes.apple.com": drifted, "api.github.com": GITHUB_OK}})
raise SystemExit(main(
    [], root=Path({root!r}),
    now=datetime(2026, 8, 7, tzinfo=timezone.utc), opener=opener,
))
"""


class SchemaDriftCliTest(unittest.TestCase):
    """Upstream changing its response shape must turn the run red, not fall
    back to the cache and publish a stale fact behind a green build."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copy(ROOT / "profile.toml", self.root / "profile.toml")
        (self.root / "README.md").write_text(SEED_README, encoding="utf-8")
        # A usable cache exists on purpose: before the exception split this
        # is exactly what got silently reused.
        (self.root / "state.json").write_text(
            json.dumps(CACHED_STATE), encoding="utf-8"
        )
        self.addCleanup(self._tmp.cleanup)

    def test_schema_drift_exits_nonzero_and_writes_nothing(self):
        before_state = (self.root / "state.json").read_text(encoding="utf-8")
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                _DRIFT_DRIVER.format(
                    scripts=str(ROOT / "scripts"),
                    tests=str(ROOT / "tests"),
                    root=str(self.root),
                ),
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("schema changed", proc.stderr)
        self.assertIn("trackName", proc.stderr)
        # The README is never written on this path, which is what makes
        # failing loudly cost nothing but visibility.
        self.assertEqual(self.readme(), SEED_README)
        self.assertEqual(
            (self.root / "state.json").read_text(encoding="utf-8"), before_state
        )

    def readme(self):
        return (self.root / "README.md").read_text(encoding="utf-8")


class WarningVisibilityTest(unittest.TestCase):
    """A transient failure still exits 0, and nobody reads stderr on a green
    weekly cron -- so under Actions the warning is also an annotation."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copy(ROOT / "profile.toml", self.root / "profile.toml")
        (self.root / "README.md").write_text(SEED_README, encoding="utf-8")
        (self.root / "state.json").write_text(
            json.dumps(CACHED_STATE), encoding="utf-8"
        )
        self.addCleanup(self._tmp.cleanup)

    def run_with_failing_itunes(self, env, error=None):
        opener = opener_for({
            "itunes.apple.com": error or OSError("boom"),
            "api.github.com": GITHUB_OK,
        })
        out, err = io.StringIO(), io.StringIO()
        # clear=True so an ambient GITHUB_ACTIONS on a real runner cannot
        # decide the outcome of either case.
        with patch.dict(os.environ, env, clear=True):
            with redirect_stdout(out), redirect_stderr(err):
                rc = main([], root=self.root, now=NOW, opener=opener)
        return rc, out.getvalue(), err.getvalue()

    def test_fallback_warning_is_annotated_under_github_actions(self):
        rc, out, err = self.run_with_failing_itunes({"GITHUB_ACTIONS": "true"})
        self.assertEqual(rc, 0)
        self.assertIn("warning: iTunes fetch failed", err)
        self.assertIn("::warning::iTunes fetch failed", out)

    def test_fallback_warning_is_plain_stderr_outside_github_actions(self):
        rc, out, err = self.run_with_failing_itunes({})
        self.assertEqual(rc, 0)
        self.assertIn("warning: iTunes fetch failed", err)
        self.assertNotIn("::warning::", out)

    def test_annotation_encodes_newlines_so_a_message_cannot_forge_commands(self):
        # Warning text can carry remote-controlled content (an HTTP reason
        # phrase, say). An unescaped newline would let it start a second
        # workflow command on its own line.
        _, out, _ = self.run_with_failing_itunes(
            {"GITHUB_ACTIONS": "true"}, error=OSError("boom\n::error::forged")
        )
        annotations = [ln for ln in out.splitlines() if ln.startswith("::")]
        self.assertEqual(len(annotations), 1, out)
        self.assertIn("%0A::error::forged", annotations[0])


if __name__ == "__main__":
    unittest.main()
