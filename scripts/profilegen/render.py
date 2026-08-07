"""Render the neofetch block. Pure — no I/O, no network, no clock."""

from __future__ import annotations

from itertools import zip_longest

from .config import Config


def _label_cell(label: str, width: int) -> str:
    """Render 'Building' as 'Building ..... ' padded to exactly `width`."""
    if not label:
        return " " * width
    dots = width - len(label) - 2
    if dots < 1:
        # Label too long for the column; degrade to a single space separator
        # rather than emitting a negative-length run of dots.
        return f"{label} "
    return f"{label} {'.' * dots} "


def _resolve(template: str, facts: dict[str, object]) -> str:
    out = template
    for key, value in facts.items():
        out = out.replace("{" + key + "}", str(value))
    return out


def render_block(cfg: Config, facts: dict[str, object]) -> str:
    body: list[str] = []
    for row in cfg.rows:
        if not row.label and not row.value:
            body.append("")
            continue
        body.append(_label_cell(row.label, cfg.label_width) + _resolve(row.value, facts))

    header = f"{cfg.username}@github"
    rule_width = max((len(line) for line in body), default=len(header))

    right = [header, "─" * rule_width, *body, "", cfg.swatch]
    left = [""] * cfg.art_offset + list(cfg.art)

    lines = [
        (l.ljust(cfg.art_width) + r).rstrip()
        for l, r in zip_longest(left, right, fillvalue="")
    ]
    return "\n".join(lines)
