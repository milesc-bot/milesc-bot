"""Swap the marker-delimited region of README.md."""

from __future__ import annotations

START = "<!--NEOFETCH:START-->"
END = "<!--NEOFETCH:END-->"


class MarkerError(Exception):
    """README.md is missing the marker comments, or they are out of order."""


def splice(readme: str, block: str) -> str:
    start = readme.find(START)
    end = readme.find(END)

    if start == -1:
        raise MarkerError(f"README.md must contain {START}")
    if end == -1:
        raise MarkerError(f"README.md must contain {END}")
    if end < start:
        raise MarkerError(f"{END} appears before {START} in README.md")

    return readme[: start + len(START)] + f"\n```text\n{block}\n```\n" + readme[end:]
