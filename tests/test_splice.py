import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from profilegen.splice import END, START, MarkerError, splice

README = f"""# Header text

{START}
old content
{END}

Footer text
"""


class SpliceTest(unittest.TestCase):
    def test_replaces_region_between_markers(self):
        out = splice(README, "NEW")
        self.assertIn("NEW", out)
        self.assertNotIn("old content", out)

    def test_preserves_text_outside_markers(self):
        out = splice(README, "NEW")
        self.assertIn("# Header text", out)
        self.assertIn("Footer text", out)

    def test_wraps_block_in_a_text_fence(self):
        out = splice(README, "NEW")
        self.assertIn("```text\nNEW\n```", out)

    def test_markers_survive_the_splice(self):
        out = splice(README, "NEW")
        self.assertIn(START, out)
        self.assertIn(END, out)

    def test_is_idempotent(self):
        once = splice(README, "NEW")
        twice = splice(once, "NEW")
        self.assertEqual(once, twice)

    def test_raises_when_start_marker_missing(self):
        with self.assertRaises(MarkerError) as ctx:
            splice(f"# Header\n{END}\n", "NEW")
        self.assertIn("must contain", str(ctx.exception))
        self.assertIn(START, str(ctx.exception))
        self.assertNotIn("appears before", str(ctx.exception))

    def test_raises_when_end_marker_missing(self):
        with self.assertRaises(MarkerError) as ctx:
            splice(f"# Header\n{START}\n", "NEW")
        self.assertIn("must contain", str(ctx.exception))
        self.assertIn(END, str(ctx.exception))
        self.assertNotIn("appears before", str(ctx.exception))

    def test_raises_when_markers_are_out_of_order(self):
        with self.assertRaises(MarkerError) as ctx:
            splice(f"{END}\nx\n{START}\n", "NEW")
        self.assertIn("before", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
