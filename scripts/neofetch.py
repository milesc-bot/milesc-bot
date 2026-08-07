#!/usr/bin/env python3
"""Regenerate the neofetch block in README.md.

Default mode rewrites README.md and state.json when the rendered block
changes. --check renders and compares without writing, exiting non-zero if
the README is stale; CI runs this on pull requests.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

from profilegen.config import load_config
from profilegen.render import render_block
from profilegen.sources import fetch_facts
from profilegen.splice import splice
from profilegen.validate import validate_block

DEFAULT_ROOT = Path(__file__).resolve().parent.parent


def main(argv=None, *, root=None, now=None, opener=urlopen) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if README.md is out of date; write nothing",
    )
    args = parser.parse_args(argv)

    root = root or DEFAULT_ROOT
    now = now or datetime.now(timezone.utc)

    config = load_config(root / "profile.toml")
    state_path = root / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    result = fetch_facts(
        config, state, now, token=os.environ.get("GITHUB_TOKEN"), opener=opener
    )
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)

    # Render and validate fully before touching the filesystem.
    block = render_block(config, result.facts)
    validate_block(block, config)

    readme_path = root / "README.md"
    current = readme_path.read_text(encoding="utf-8")
    updated = splice(current, block)

    if args.check:
        if updated != current:
            print("README.md is out of date; run scripts/neofetch.py", file=sys.stderr)
            return 1
        print("README.md is up to date")
        return 0

    if updated == current:
        print("no change")
        return 0

    readme_path.write_text(updated, encoding="utf-8")
    state_path.write_text(
        json.dumps(result.state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("README.md updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
