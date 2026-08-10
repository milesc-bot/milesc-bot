"""Fetch live facts, degrading to the committed cache when a source fails."""

from __future__ import annotations

import json
import urllib.error
from dataclasses import dataclass
from datetime import datetime
from urllib.request import Request, urlopen

from .config import Config

ITUNES_URL = "https://itunes.apple.com/lookup?id={app_id}&country={country}"
GITHUB_URL = "https://api.github.com/users/{username}"

_ITUNES_KEYS = (
    "trackName",
    "sellerName",
    "version",
    "currentVersionReleaseDate",
    "releaseDate",
    "minimumOsVersion",
)
_GITHUB_KEYS = ("created_at", "public_repos")

TIMEOUT = 15

# A fetch can fail two ways, and they deserve opposite treatment.
#
# Transient / legitimate-miss: the network is down, the API rate-limits or
# 5xxs us, the body does not parse as JSON, or the lookup genuinely matched
# nothing (the resultCount==0 guard below raises ValueError). None of these
# mean our code is wrong, so we warn and keep publishing the committed cache.
#
# Structural: Apple or GitHub renamed a field, or our parsing is broken, so
# `record[key]` blows up. Falling back to the cache here would keep asserting
# a stale app version indefinitely behind a green weekly cron that nobody
# reads the stderr of -- a false public claim. These must go red instead.
# The README is never written on that path, so failing loudly costs only
# visibility.
#
# Hierarchy note, since the except order below depends on it: HTTPError <-
# URLError <- OSError, TimeoutError <- OSError, JSONDecodeError <- ValueError.
# The transient tuple therefore collapses to (OSError, ValueError); members
# are spelled out so a reader can see what is deliberately covered. Neither
# tuple's members subclass the other's, so the two branches cannot poach each
# other's exceptions.
_TRANSIENT_ERRORS = (
    urllib.error.HTTPError,
    urllib.error.URLError,
    TimeoutError,
    OSError,
    json.JSONDecodeError,
    ValueError,
)
_STRUCTURAL_ERRORS = (KeyError, TypeError, AttributeError)


@dataclass(frozen=True)
class FetchResult:
    facts: dict[str, object]
    state: dict
    warnings: tuple[str, ...]


def humanize_months(start: datetime, now: datetime) -> str:
    months = (now.year - start.year) * 12 + (now.month - start.month)
    if now.day < start.day:
        months -= 1
    if months <= 0:
        return "less than a month"
    if months == 1:
        return "1 month"
    return f"{months} months"


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _get_json(url: str, token: str | None, opener) -> dict:
    headers = {"User-Agent": "milesc-bot-profile", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with opener(Request(url, headers=headers), timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def _fetch_itunes(cfg: Config, now: datetime, opener) -> dict:
    # itunes.apple.com sits behind an Akamai edge cache with ~20h max-age and
    # ignores Cache-Control/Pragma no-cache request headers. Without a
    # cache-busting query parameter this can silently serve a stale version
    # for up to ~20 hours, which would publish a non-live app_version. The
    # buster is derived from `now` (not a fresh clock read) so the URL stays
    # deterministic under test.
    url = ITUNES_URL.format(app_id=cfg.app_id, country=cfg.country) + f"&_cb={int(now.timestamp())}"
    payload = _get_json(url, None, opener)
    if not payload.get("resultCount"):
        # An empty result is a lookup failure, not a blank app. Treating it as
        # success would publish an empty version field.
        raise ValueError("iTunes lookup returned resultCount 0")
    record = payload["results"][0]
    return {key: record[key] for key in _ITUNES_KEYS}


def _fetch_github(cfg: Config, token: str | None, opener) -> dict:
    payload = _get_json(GITHUB_URL.format(username=cfg.username), token, opener)
    return {key: payload[key] for key in _GITHUB_KEYS}


def fetch_facts(
    cfg: Config,
    state: dict,
    now: datetime,
    token: str | None = None,
    opener=urlopen,
) -> FetchResult:
    new_state = dict(state)
    warnings: list[str] = []

    for name, label, fetch in (
        ("itunes", "iTunes", lambda: _fetch_itunes(cfg, now, opener)),
        ("github", "GitHub", lambda: _fetch_github(cfg, token, opener)),
    ):
        try:
            new_state[name] = fetch()
        except _STRUCTURAL_ERRORS as exc:
            # Deliberately first. The tuples are disjoint so the order is not
            # load-bearing today, but keeping the must-fail branch ahead of
            # the broad OSError/ValueError branch means widening the latter
            # can never silently turn a schema change back into a warning.
            raise RuntimeError(
                f"{label} response schema changed, or our parsing of it is "
                f"broken: {type(exc).__name__}: {exc}. Refusing to fall back "
                f"to the cached value -- that would republish a stale fact "
                f"behind a green run. Fix the field list in "
                f"profilegen/sources.py."
            ) from exc
        except _TRANSIENT_ERRORS as exc:
            if name not in new_state:
                raise RuntimeError(
                    f"{label} fetch failed and no cached value exists: {exc}"
                ) from exc
            warnings.append(f"{label} fetch failed, using cached value: {exc}")

    app = new_state["itunes"]
    github = new_state["github"]

    facts: dict[str, object] = {
        "app_name": app["trackName"],
        "app_company": app["sellerName"],
        "app_version": app["version"],
        "app_release_date": app["currentVersionReleaseDate"][:10],
        "app_min_ios": app["minimumOsVersion"].removesuffix(".0"),
        "app_shipping": humanize_months(_parse_ts(app["releaseDate"]), now),
        "uptime": humanize_months(_parse_ts(github["created_at"]), now),
        "public_repos": github["public_repos"],
    }
    return FetchResult(facts=facts, state=new_state, warnings=tuple(warnings))
