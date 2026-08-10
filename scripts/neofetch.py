#!/usr/bin/env python3
"""Regenerate the neofetch block in README.md.

Default mode rewrites README.md and state.json when the rendered block
changes. --check renders and compares without writing, exiting non-zero if
the README is stale; CI runs this on pull requests.

--offline skips network fetching entirely and builds facts from the
committed state.json cache alone. It composes with --check (CI uses
`--check --offline` so pull requests never depend on live iTunes/GitHub
availability) or runs standalone. The weekly `neofetch` workflow is the
only thing that talks to the network and refreshes the cache; CI only
verifies README.md is consistent with what's already committed.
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
from profilegen.sources import fetch_facts, humanize_months
from profilegen.splice import splice
from profilegen.validate import validate_block

DEFAULT_ROOT = Path(__file__).resolve().parent.parent


def _emit_warning(text: str) -> None:
    """Print a warning to stderr, and annotate it when running under Actions.

    A cache fallback leaves the run green, and nobody reads stderr on a green
    weekly cron. Under GitHub Actions the same text is also emitted as a
    `::warning::` workflow command (stdout, where the runner looks for
    commands) so the fallback shows up in the workflow UI and run summary
    instead of being buried in the log.
    """
    print(f"warning: {text}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS"):
        # Workflow commands are newline-delimited, and this text can carry
        # remote-controlled content (an HTTP reason phrase, say), so encode
        # the characters that could otherwise terminate or forge a command.
        encoded = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::warning::{encoded}", flush=True)


def _parse_ts(value: str):
    """Same parsing profilegen.sources uses internally; duplicated here so
    the offline path never imports a private helper across the module
    boundary."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _facts_from_cache(state: dict, now) -> dict[str, object]:
    """Build facts entirely from the committed state.json cache.

    Mirrors the post-fetch assembly step in profilegen.sources.fetch_facts,
    but performs zero network I/O and never falls back to a partial fetch:
    both sources must already be present in `state`, or this raises.
    """
    missing = [name for name in ("itunes", "github") if name not in state]
    if missing:
        raise RuntimeError(
            "--offline requires state.json to already contain cached "
            + " and ".join(missing)
            + " data; run scripts/neofetch.py once without --offline (or "
            "let the weekly neofetch workflow run) to populate it"
        )
    app = state["itunes"]
    github = state["github"]
    return {
        "app_name": app["trackName"],
        "app_company": app["sellerName"],
        "app_version": app["version"],
        "app_release_date": app["currentVersionReleaseDate"][:10],
        "app_min_ios": app["minimumOsVersion"].removesuffix(".0"),
        "app_shipping": humanize_months(_parse_ts(app["releaseDate"]), now),
        "uptime": humanize_months(_parse_ts(github["created_at"]), now),
        "public_repos": github["public_repos"],
    }


def main(argv=None, *, root=None, now=None, opener=urlopen) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if README.md is out of date; write nothing",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help=(
            "never contact the network; build facts from the committed "
            "state.json cache only. Fails clearly if state.json is missing "
            "or lacks a needed source rather than fetching or emitting "
            "placeholders."
        ),
    )
    args = parser.parse_args(argv)

    root = root or DEFAULT_ROOT
    now = now or datetime.now(timezone.utc)

    config = load_config(root / "profile.toml")
    state_path = root / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    if args.offline:
        if not state_path.exists():
            print(
                f"error: --offline requires a committed state.json; none found at {state_path}",
                file=sys.stderr,
            )
            return 1
        try:
            facts = _facts_from_cache(state, now)
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        new_state = state
    else:
        result = fetch_facts(
            config, state, now, token=os.environ.get("GITHUB_TOKEN"), opener=opener
        )
        for warning in result.warnings:
            _emit_warning(warning)
        facts = result.facts
        new_state = result.state

    # Render and validate fully before touching the filesystem.
    block = render_block(config, facts)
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
        json.dumps(new_state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("README.md updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
