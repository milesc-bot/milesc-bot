"""Reject any block that must not reach README.md."""

from __future__ import annotations

from .config import Config


class ValidationError(Exception):
    """The rendered block is unfit to publish."""


def validate_block(block: str, cfg: Config) -> None:
    if not block.strip():
        raise ValidationError("rendered block is empty")

    header = f"{cfg.username}@github"
    if header not in block:
        raise ValidationError(f"rendered block is missing header {header!r}")

    for number, line in enumerate(block.split("\n"), start=1):
        # len() on a str counts characters, not bytes — correct for the
        # multi-byte box-drawing and block glyphs used in the art.
        if len(line) > cfg.max_width:
            raise ValidationError(
                f"line {number} is {len(line)} chars, exceeds max_width "
                f"{cfg.max_width}: {line!r}"
            )

    if "{" in block or "}" in block:
        raise ValidationError(
            "unresolved template placeholder in block — check profile.toml "
            "for a misspelled {fact} name"
        )
