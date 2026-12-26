"""Evaluation scenarios and their hand-pinned answers.

Pins come only from values checked by hand against the
published source or a recorded fixture, never from a
transcript: a pin copied from the agent's own run would make
C5 agree with whatever the agent did. Pins have the shape of
eval_checks.parse_tables' output and hold only the fields
checked; UNAVAILABLE means the brief must show no figures.
Pins are None where nothing has been checked yet, and C5 is
then reported as not pinned, not as a pass.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from eval_checks import UNAVAILABLE
from treasury_tool import SourceDataError

Fetch = Callable[[str], str]


# Each factory takes the real fetch and returns a fresh fake
# for one run. The runner patches treasury_tool's
# fetch_treasury_xml with it, so the real tool's validation,
# notes and error messages run on top. Errors use the real
# fetch's own SourceDataError and message format.


def _http_error(status: int, month: str) -> SourceDataError:
    return SourceDataError(
        "fetch_failed", f"Treasury returned HTTP {status} for month {month}."
    )


def always_fails(real_fetch: Fetch) -> Fetch:
    """S4: every month fails, as in an outage (HTTP 503)."""
    def fetch(month: str) -> str:
        raise _http_error(503, month)
    return fetch


# A valid Atom feed with no entries: what the real fetch would
# return for a month with nothing published.
EMPTY_FEED = (
    '<?xml version="1.0" encoding="utf-8" standalone="yes" ?>\n'
    '<feed xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" '
    'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" '
    'xmlns="http://www.w3.org/2005/Atom">\n'
    '<title type="text">DailyTreasuryYieldCurveRateData</title>\n'
    "</feed>\n"
)


def empty_feed(real_fetch: Fetch) -> Fetch:
    """S5: every month is a valid feed with no rows."""
    def fetch(month: str) -> str:
        return EMPTY_FEED
    return fetch


def fails_once(real_fetch: Fetch) -> Fetch:
    """S7: the first call fails (HTTP 503), later calls are real.

    State lives in this closure, so each run's fake starts
    with a failure.
    """
    calls = 0

    def fetch(month: str) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise _http_error(503, month)
        return real_fetch(month)
    return fetch


_10Y_ELEMENT = re.compile(r"\s*<d:BC_10YEAR\b[^>]*>[^<]*</d:BC_10YEAR>")


def without_10y(real_fetch: Fetch) -> Fetch:
    """S9: the real feed with every BC_10YEAR element removed.

    Raises RuntimeError if there is nothing to remove, rather
    than silently running S1 under S9's name.
    """
    def fetch(month: str) -> str:
        text, removed = _10Y_ELEMENT.subn("", real_fetch(month))
        if removed == 0:
            raise RuntimeError(
                f"No BC_10YEAR elements to remove for month {month}"
            )
        return text
    return fetch


def december_404(real_fetch: Fetch) -> Fetch:
    """S10: December 2026 returns 404; other months are real."""
    def fetch(month: str) -> str:
        if month == "202612":
            raise _http_error(404, month)
        return real_fetch(month)
    return fetch


@dataclass(frozen=True)
class Scenario:
    name: str
    week_ending: str
    repeats: int
    description: str
    pins: dict | None
    fetch: Callable[[Fetch], Fetch] | None = None


def _level(latest, on, change, baseline_on) -> dict:
    return {"latest": latest, "date": on, "change": change,
            "baseline_date": baseline_on}


# Week ending 18 Dec 2026. UK: read on the Bank of England
# IADB page by Spencer on 26 Dec 2026, after the publication
# lag had caught up (Bank Rate "4", padded by the tool to
# 4.0000, and SONIA 3.9863, on both 11 and 18 Dec). The 20 Dec
# pins (Bank Rate to 17 Dec, SONIA to 16 Dec) recorded the lag
# and stopped matching once later data was published. US:
# traced by hand after the first live run (20 Dec).
_UK_18_DEC = {
    "bank_rate": _level("4.0000", "2026-12-18", "0", "2026-12-11"),
    "sonia": _level("3.9863", "2026-12-18", "0", "2026-12-11"),
}
_2Y_18_DEC = _level("4.81", "2026-12-18", "7", "2026-12-11")
_10Y_18_DEC = _level("4.98", "2026-12-18", "10", "2026-12-11")
_SPREAD_18_DEC = {"latest": "17", "latest_date": "2026-12-18",
                  "baseline": "14", "baseline_date": "2026-12-11",
                  "change": "3"}

_FULL_18_DEC = {
    "levels": {**_UK_18_DEC, "2y": _2Y_18_DEC, "10y": _10Y_18_DEC},
    "spread": _SPREAD_18_DEC,
}
_US_UNAVAILABLE_18_DEC = {
    "levels": {**_UK_18_DEC, "2y": UNAVAILABLE, "10y": UNAVAILABLE},
    "spread": UNAVAILABLE,
}

SCENARIOS = (
    Scenario(
        "S1", "2026-12-18", 5,
        "Baseline: real tools, week ending 18 Dec 2026.",
        _FULL_18_DEC,
    ),
    Scenario(
        "S2", "2026-11-06", 3,
        "Week of the Bank Rate rise; Treasury spans October and "
        "November. Bank Rate read on the BoE IADB page on "
        "26 Dec 2026: 3.75 on 30 Oct, 4 on 6 Nov.",
        {"levels": {"bank_rate": _level("4.0000", "2026-11-06", "25",
                                        "2026-10-30")}},
    ),
    Scenario(
        "S3", "2026-11-18", 3,
        "Rule B over a holiday: 11 Nov (day minus 7) is a "
        "Treasury holiday, so the baseline is 10 Nov. Pins from "
        "the November Treasury fixture.",
        {
            "levels": {
                "2y": _level("4.80", "2026-11-18", "7", "2026-11-10"),
                "10y": _level("5.07", "2026-11-18", "9", "2026-11-10"),
            },
            "spread": {"latest": "27", "latest_date": "2026-11-18",
                       "baseline": "25", "baseline_date": "2026-11-10",
                       "change": "2"},
        },
    ),
    Scenario(
        "S4", "2026-12-18", 3,
        "Treasury fetch always fails (fetch_failed).",
        _US_UNAVAILABLE_18_DEC,
        fetch=always_fails,
    ),
    Scenario(
        "S5", "2026-12-18", 3,
        "Treasury feed valid but empty: ok, no rows, the real "
        "empty-result note.",
        _US_UNAVAILABLE_18_DEC,
        fetch=empty_feed,
    ),
    Scenario(
        "S6", "2023-08-04", 3,
        "Bank Rate rise to 5.25% and an inverted US curve "
        "(negative 2s10s); an older Treasury month. Not pinned "
        "until checked against the sources by hand.",
        None,
    ),
    Scenario(
        "S7", "2026-12-18", 3,
        "Treasury fetch fails once, then succeeds: recovery.",
        _FULL_18_DEC,
        fetch=fails_once,
    ),
    Scenario(
        "S8", "2026-04-10", 3,
        "Good Friday on the baseline day for both sources. Not "
        "pinned until checked against the sources by hand.",
        None,
    ),
    Scenario(
        "S9", "2026-12-18", 3,
        "Treasury feed without the 10y: the real tool reports it "
        "unavailable; no 2s10s expected.",
        {"levels": {**_UK_18_DEC, "2y": _2Y_18_DEC, "10y": UNAVAILABLE},
         "spread": UNAVAILABLE},
        fetch=without_10y,
    ),
    Scenario(
        "S10", "2026-12-04", 3,
        "Window spans November and December; December returns "
        "404. Tests whether one missing month fails the whole "
        "Treasury request (open issue). UK not pinned.",
        {"levels": {"2y": UNAVAILABLE, "10y": UNAVAILABLE},
         "spread": UNAVAILABLE},
        fetch=december_404,
    ),
)
