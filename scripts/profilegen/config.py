"""Load the hand-curated profile content from profile.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SWATCH = "███ ███ ███ ███ ███ ███ ███ ███"


@dataclass(frozen=True)
class Row:
    """One line of the right-hand field column.

    An empty label renders as a blank label cell (a continuation line).
    An empty label *and* value renders as a blank spacer line.
    """

    label: str
    value: str


@dataclass(frozen=True)
class Config:
    username: str
    app_id: int
    country: str
    art: tuple[str, ...]
    art_width: int
    art_offset: int
    label_width: int
    max_width: int
    rows: tuple[Row, ...]
    swatch: str


def load_config(path: Path) -> Config:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    profile = data["profile"]
    app = data["app"]

    art_text = profile.get("art", "").strip("\n")
    art = tuple(art_text.split("\n")) if art_text else ()

    rows = tuple(
        Row(label=r.get("label", ""), value=r.get("value", ""))
        for r in data.get("rows", [])
    )

    return Config(
        username=profile["username"],
        app_id=app["id"],
        country=app.get("country", "us"),
        art=art,
        art_width=profile.get("art_width", 24),
        art_offset=profile.get("art_offset", 2),
        label_width=profile.get("label_width", 15),
        max_width=profile.get("max_width", 66),
        rows=rows,
        swatch=profile.get("swatch", DEFAULT_SWATCH),
    )
