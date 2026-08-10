import copy
import json
import unittest
import urllib.error
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from profilegen.config import Config
from profilegen.sources import FetchResult, fetch_facts, humanize_months

ITUNES_OK = {
    "resultCount": 1,
    "results": [
        {
            "trackName": "PonderFit",
            "sellerName": "Ponder Fitness LLC",
            "version": "1.4.4",
            "currentVersionReleaseDate": "2026-07-24T16:32:54Z",
            "releaseDate": "2025-12-05T08:00:00Z",
            "minimumOsVersion": "17.0",
            "description": "a very long field we do not want cached",
        }
    ],
}
GITHUB_OK = {"created_at": "2025-10-23T21:28:12Z", "public_repos": 7, "bio": None}

NOW = datetime(2026, 8, 7, tzinfo=timezone.utc)


def make_cfg():
    return Config(
        username="milesc-bot", app_id=6752879800, country="us", art=(),
        art_width=24, art_offset=2, label_width=15, max_width=66,
        rows=(), swatch="█",
    )


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def opener_for(mapping):
    """Build an opener that dispatches on substring of the request URL."""
    def _open(request, timeout=None):
        url = request.full_url
        for needle, payload in mapping.items():
            if needle in url:
                if isinstance(payload, Exception):
                    raise payload
                return FakeResponse(json.dumps(payload).encode("utf-8"))
        raise AssertionError(f"unexpected URL: {url}")
    return _open


class HumanizeMonthsTest(unittest.TestCase):
    def test_account_uptime_matches_verified_value(self):
        start = datetime(2025, 10, 23, tzinfo=timezone.utc)
        self.assertEqual(humanize_months(start, NOW), "9 months")

    def test_app_shipping_matches_verified_value(self):
        start = datetime(2025, 12, 5, tzinfo=timezone.utc)
        self.assertEqual(humanize_months(start, NOW), "8 months")

    def test_singular_month(self):
        start = datetime(2026, 7, 1, tzinfo=timezone.utc)
        self.assertEqual(humanize_months(start, NOW), "1 month")

    def test_under_one_month(self):
        start = datetime(2026, 8, 1, tzinfo=timezone.utc)
        self.assertEqual(humanize_months(start, NOW), "less than a month")

    def test_day_of_month_not_yet_reached_rounds_down(self):
        start = datetime(2025, 8, 20, tzinfo=timezone.utc)
        self.assertEqual(humanize_months(start, NOW), "11 months")


class FetchFactsTest(unittest.TestCase):
    def test_builds_all_facts_from_live_responses(self):
        result = fetch_facts(
            make_cfg(), {}, NOW,
            opener=opener_for({"itunes.apple.com": ITUNES_OK, "api.github.com": GITHUB_OK}),
        )
        self.assertEqual(result.facts["app_name"], "PonderFit")
        self.assertEqual(result.facts["app_company"], "Ponder Fitness LLC")
        self.assertEqual(result.facts["app_version"], "1.4.4")
        self.assertEqual(result.facts["app_release_date"], "2026-07-24")
        self.assertEqual(result.facts["app_min_ios"], "17")
        self.assertEqual(result.facts["app_shipping"], "8 months")
        self.assertEqual(result.facts["uptime"], "9 months")
        self.assertEqual(result.facts["public_repos"], 7)
        self.assertEqual(result.warnings, ())

    def test_state_caches_only_needed_fields(self):
        result = fetch_facts(
            make_cfg(), {}, NOW,
            opener=opener_for({"itunes.apple.com": ITUNES_OK, "api.github.com": GITHUB_OK}),
        )
        self.assertNotIn("description", result.state["itunes"])
        self.assertNotIn("bio", result.state["github"])
        self.assertEqual(result.state["itunes"]["version"], "1.4.4")
        self.assertEqual(result.state["github"]["public_repos"], 7)

    def test_falls_back_to_cache_when_itunes_fails(self):
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        result = fetch_facts(
            make_cfg(), cached, NOW,
            opener=opener_for({
                "itunes.apple.com": OSError("boom"),
                "api.github.com": GITHUB_OK,
            }),
        )
        self.assertEqual(result.facts["app_version"], "1.4.4")
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("iTunes", result.warnings[0])

    def test_result_count_zero_is_a_failure_not_an_empty_result(self):
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        result = fetch_facts(
            make_cfg(), cached, NOW,
            opener=opener_for({
                "itunes.apple.com": {"resultCount": 0, "results": []},
                "api.github.com": GITHUB_OK,
            }),
        )
        self.assertEqual(result.facts["app_version"], "1.4.4")
        self.assertIn("iTunes", result.warnings[0])

    def test_http_error_falls_back_to_cache(self):
        # HTTPError <- URLError <- OSError. A 503 from Apple's edge is
        # transient, not a defect in this repo: warn and keep the cache.
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        result = fetch_facts(
            make_cfg(), cached, NOW,
            opener=opener_for({
                "itunes.apple.com": urllib.error.HTTPError(
                    "https://itunes.apple.com/lookup", 503,
                    "Service Unavailable", None, None,
                ),
                "api.github.com": GITHUB_OK,
            }),
        )
        self.assertEqual(result.facts["app_version"], "1.4.4")
        self.assertIn("iTunes", result.warnings[0])

    def test_truncated_json_body_falls_back_to_cache(self):
        # JSONDecodeError <- ValueError. A half-delivered body is a transport
        # failure, so it must not be mistaken for a schema change.
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        result = fetch_facts(
            make_cfg(), cached, NOW,
            opener=opener_for({
                "itunes.apple.com": json.JSONDecodeError(
                    "Expecting value", '{"resultCount":', 15
                ),
                "api.github.com": GITHUB_OK,
            }),
        )
        self.assertEqual(result.facts["app_version"], "1.4.4")
        self.assertIn("iTunes", result.warnings[0])

    def test_schema_drift_raises_instead_of_silently_using_the_cache(self):
        # The regression this split exists for. Apple renaming or dropping a
        # field used to surface as `warning: iTunes fetch failed, using
        # cached value: 'trackName'` on stderr with exit 0 -- invisible on a
        # green weekly cron, so the profile would keep asserting a stale
        # version indefinitely. A cache IS present here; the point is that it
        # must NOT be used.
        drifted = copy.deepcopy(ITUNES_OK)
        del drifted["results"][0]["trackName"]
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        with self.assertRaises(RuntimeError) as ctx:
            fetch_facts(
                make_cfg(), cached, NOW,
                opener=opener_for({
                    "itunes.apple.com": drifted,
                    "api.github.com": GITHUB_OK,
                }),
            )
        self.assertIn("schema changed", str(ctx.exception))
        self.assertIn("trackName", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, KeyError)

    def test_malformed_record_shape_raises_rather_than_warning(self):
        # `results` holding something that is not a mapping is the same class
        # of problem as a renamed key -- our parsing no longer matches the
        # payload -- and surfaces as TypeError rather than KeyError.
        malformed = {"resultCount": 1, "results": ["not a record"]}
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        with self.assertRaises(RuntimeError) as ctx:
            fetch_facts(
                make_cfg(), cached, NOW,
                opener=opener_for({
                    "itunes.apple.com": malformed,
                    "api.github.com": GITHUB_OK,
                }),
            )
        self.assertIn("schema changed", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, TypeError)

    def test_github_schema_drift_also_raises(self):
        # Same rule on the other source, so the split is not iTunes-specific.
        cached = {"itunes": ITUNES_OK["results"][0], "github": GITHUB_OK}
        drifted_github = {k: v for k, v in GITHUB_OK.items() if k != "public_repos"}
        with self.assertRaises(RuntimeError) as ctx:
            fetch_facts(
                make_cfg(), cached, NOW,
                opener=opener_for({
                    "itunes.apple.com": ITUNES_OK,
                    "api.github.com": drifted_github,
                }),
            )
        self.assertIn("GitHub", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, KeyError)

    def test_raises_when_source_fails_and_no_cache_exists(self):
        with self.assertRaises(RuntimeError) as ctx:
            fetch_facts(
                make_cfg(), {}, NOW,
                opener=opener_for({
                    "itunes.apple.com": OSError("boom"),
                    "api.github.com": GITHUB_OK,
                }),
            )
        self.assertIn("no cached value", str(ctx.exception))

    def test_never_emits_placeholder_strings(self):
        result = fetch_facts(
            make_cfg(), {}, NOW,
            opener=opener_for({"itunes.apple.com": ITUNES_OK, "api.github.com": GITHUB_OK}),
        )
        for key, value in result.facts.items():
            self.assertNotIn(str(value).lower(), {"", "none", "unknown", "n/a"}, key)

    def test_itunes_request_is_cache_busted_from_now(self):
        # itunes.apple.com sits behind an Akamai edge cache (~20h max-age)
        # that ignores Cache-Control/Pragma no-cache request headers, so a
        # plain lookup URL can silently serve a stale app_version. The fix
        # appends a cache-busting query param derived from the frozen `now`
        # passed into fetch_facts. Pin it here so a future refactor can't
        # silently drop it and reintroduce the staleness bug.
        captured_urls = []

        def _capturing_opener(mapping):
            inner = opener_for(mapping)

            def _open(request, timeout=None):
                captured_urls.append(request.full_url)
                return inner(request, timeout=timeout)

            return _open

        fetch_facts(
            make_cfg(), {}, NOW,
            opener=_capturing_opener({"itunes.apple.com": ITUNES_OK, "api.github.com": GITHUB_OK}),
        )
        itunes_urls = [url for url in captured_urls if "itunes.apple.com" in url]
        self.assertEqual(len(itunes_urls), 1)
        self.assertIn(f"_cb={int(NOW.timestamp())}", itunes_urls[0])


if __name__ == "__main__":
    unittest.main()
