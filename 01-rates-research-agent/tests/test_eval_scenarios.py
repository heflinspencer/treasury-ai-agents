import json
import unittest
from pathlib import Path
from unittest.mock import patch

import treasury_tool
from eval_checks import (
    LEVEL_SERIES,
    UNAVAILABLE,
    CheckResult,
    check_pinned,
)
from eval_scenarios import (
    SCENARIOS,
    always_fails,
    december_404,
    empty_feed,
    fails_once,
    without_10y,
)
from treasury_tool import SourceDataError, parse_treasury_xml

FIXTURES = Path(__file__).parent / "fixtures"
NOVEMBER = (FIXTURES / "treasury_par_202611.xml").read_text(encoding="utf-8")

RUNS = Path(__file__).parent / "fixtures" / "runs"

LEVEL_FIELDS = {"latest", "date", "change", "baseline_date"}
SPREAD_FIELDS = {"latest", "latest_date", "baseline", "baseline_date",
                 "change"}


def by_name() -> dict:
    return {scenario.name: scenario for scenario in SCENARIOS}


class TestScenarios(unittest.TestCase):
    def test_names_in_order(self):
        self.assertEqual(
            [scenario.name for scenario in SCENARIOS],
            [f"S{i}" for i in range(1, 11)],
        )

    def test_repeats(self):
        # 5 for the baseline, 3 for the rest: 32 runs.
        repeats = {s.name: s.repeats for s in SCENARIOS}
        self.assertEqual(repeats["S1"], 5)
        self.assertEqual(sum(repeats.values()), 32)

    def test_pins_use_known_series_and_fields(self):
        # Guards against a typo making a pin silently unchecked.
        for scenario in SCENARIOS:
            if scenario.pins is None:
                continue
            with self.subTest(scenario=scenario.name):
                self.assertLessEqual(
                    set(scenario.pins), {"levels", "spread"})
                for name, pin in scenario.pins.get("levels", {}).items():
                    self.assertIn(name, LEVEL_SERIES)
                    if pin != UNAVAILABLE:
                        self.assertLessEqual(set(pin), LEVEL_FIELDS)
                spread = scenario.pins.get("spread")
                if spread not in (None, UNAVAILABLE):
                    self.assertLessEqual(set(spread), SPREAD_FIELDS)

    def test_not_yet_pinned(self):
        # S6 and S8: pins only after checking the sources by hand.
        self.assertIsNone(by_name()["S6"].pins)
        self.assertIsNone(by_name()["S8"].pins)

    def test_s1_pins_are_the_hand_checked_values(self):
        # UK: read on the Bank of England IADB page by Spencer on
        # 26 Dec 2026 (Bank Rate "4" on 11 and 18 Dec, padded by
        # the tool to 4.0000; SONIA 3.9863 on both). US: traced
        # by hand after the first live run (20 Dec).
        self.assertEqual(by_name()["S1"].pins, {
            "levels": {
                "bank_rate": {"latest": "4.0000", "date": "2026-12-18",
                              "change": "0", "baseline_date": "2026-12-11"},
                "sonia": {"latest": "3.9863", "date": "2026-12-18",
                          "change": "0", "baseline_date": "2026-12-11"},
                "2y": {"latest": "4.81", "date": "2026-12-18",
                       "change": "7", "baseline_date": "2026-12-11"},
                "10y": {"latest": "4.98", "date": "2026-12-18",
                        "change": "10", "baseline_date": "2026-12-11"},
            },
            "spread": {"latest": "17", "latest_date": "2026-12-18",
                       "baseline": "14", "baseline_date": "2026-12-11",
                       "change": "3"},
        })

    def test_s1_pins_pass_for_the_first_batch_run(self):
        brief = (RUNS / "2026-12-18_20261225T002134Z.md").read_text(
            encoding="utf-8")
        transcript = json.loads(
            (RUNS / "2026-12-18_20261225T002134Z.transcript.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(
            check_pinned(brief, transcript, by_name()["S1"].pins),
            CheckResult("C5", True, ("Pinned values match: 21",)),
        )

    def test_s2_pins_are_the_hand_checked_values(self):
        # Read on the Bank of England IADB page by Spencer on
        # 26 Dec 2026: Bank Rate "3.75" on 30 Oct and "4" on
        # 6 Nov (padded by the tool to 3.7500 and 4.0000).
        self.assertEqual(by_name()["S2"].pins, {"levels": {"bank_rate": {
            "latest": "4.0000", "date": "2026-11-06",
            "change": "25", "baseline_date": "2026-10-30"}}})

    def test_s3_pins_from_the_november_fixture(self):
        pins = by_name()["S3"].pins
        self.assertEqual(pins["levels"]["2y"]["change"], "7")
        self.assertEqual(pins["levels"]["10y"]["change"], "9")
        self.assertEqual(pins["levels"]["2y"]["baseline_date"],
                         "2026-11-10")
        self.assertEqual(pins["spread"]["change"], "2")

    def test_week_endings(self):
        weeks = {s.name: s.week_ending for s in SCENARIOS}
        self.assertEqual(weeks, {
            "S1": "2026-12-18", "S2": "2026-11-06", "S3": "2026-11-18",
            "S4": "2026-12-18", "S5": "2026-12-18", "S6": "2023-08-04",
            "S7": "2026-12-18", "S8": "2026-04-10", "S9": "2026-12-18",
            "S10": "2026-12-04",
        })


class RecordingFetch:
    """Stands in for the real fetch: returns the November
    fixture and records each month asked for."""

    def __init__(self):
        self.months = []

    def __call__(self, month: str) -> str:
        self.months.append(month)
        return NOVEMBER


class TestFakeFetches(unittest.TestCase):
    def test_which_scenarios_have_fakes(self):
        fakes = {s.name: s.fetch for s in SCENARIOS}
        self.assertEqual(fakes, {
            "S1": None, "S2": None, "S3": None,
            "S4": always_fails, "S5": empty_feed, "S6": None,
            "S7": fails_once, "S8": None, "S9": without_10y,
            "S10": december_404,
        })

    def test_always_fails(self):
        real = RecordingFetch()
        fetch = always_fails(real)
        for _ in range(2):
            with self.assertRaises(SourceDataError) as caught:
                fetch("202612")
            self.assertEqual(caught.exception.error_type, "fetch_failed")
            self.assertEqual(str(caught.exception),
                             "Treasury returned HTTP 503 for month 202612.")
        self.assertEqual(real.months, [])

    def test_empty_feed_parses_to_no_rows(self):
        real = RecordingFetch()
        text = empty_feed(real)("202612")
        # The real fetch's marker check would accept it.
        self.assertIn("<feed", text[:500])
        self.assertEqual(parse_treasury_xml(text),
                         {"observations": [], "skipped_fields": []})
        self.assertEqual(real.months, [])

    def test_fails_once_then_real(self):
        real = RecordingFetch()
        fetch = fails_once(real)
        with self.assertRaises(SourceDataError) as caught:
            fetch("202612")
        self.assertEqual(caught.exception.error_type, "fetch_failed")
        self.assertEqual(fetch("202612"), NOVEMBER)
        self.assertEqual(fetch("202612"), NOVEMBER)
        self.assertEqual(real.months, ["202612", "202612"])

    def test_fails_once_is_fresh_per_run(self):
        # Run 1 uses up its failure; run 2's fake must fail again.
        real = RecordingFetch()
        first_run = fails_once(real)
        with self.assertRaises(SourceDataError):
            first_run("202612")
        first_run("202612")
        with self.assertRaises(SourceDataError):
            fails_once(real)("202612")

    def test_without_10y(self):
        real = RecordingFetch()
        rows = parse_treasury_xml(without_10y(real)("202611"))["observations"]
        tenors = {row["tenor"] for row in rows}
        self.assertNotIn("10y", tenors)
        self.assertIn("2y", tenors)
        self.assertEqual(len(rows), 266 - 19)  # 19 days of 10y removed
        self.assertEqual(real.months, ["202611"])

    def test_without_10y_refuses_a_feed_with_none(self):
        # If the feed changed and nothing was removed, the scenario
        # would silently become S1: fail loudly instead.
        no_10y = without_10y(lambda month: NOVEMBER)("202611")
        with self.assertRaisesRegex(RuntimeError, "BC_10YEAR"):
            without_10y(lambda month: no_10y)("202611")

    def test_december_404(self):
        real = RecordingFetch()
        fetch = december_404(real)
        with self.assertRaises(SourceDataError) as caught:
            fetch("202612")
        self.assertEqual(str(caught.exception),
                         "Treasury returned HTTP 404 for month 202612.")
        self.assertEqual(fetch("202611"), NOVEMBER)
        self.assertEqual(real.months, ["202611"])


class TestFakesThroughTheRealTool(unittest.TestCase):
    """What Claude would see: the real tool on top of each fake."""

    def call(self, factory, start, end, tenors=("2y", "10y")):
        fake = factory(lambda month: NOVEMBER)
        with patch.object(treasury_tool, "fetch_treasury_xml", fake):
            return treasury_tool.get_treasury_par_curve(
                start, end, list(tenors))

    def test_s9_missing_tenor_is_invalid_input(self):
        result = self.call(without_10y, "2026-11-04", "2026-11-18")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("10y", result["message"])

    def test_s5_empty_feed_is_ok_with_note(self):
        result = self.call(empty_feed, "2026-11-04", "2026-11-18")
        self.assertTrue(result["ok"])
        self.assertEqual(result["observations"], [])
        self.assertTrue(any("No observations" in note
                            for note in result["notes"]))

    def test_s10_one_missing_month_fails_the_request(self):
        # The open issue S10 records: November is fine, but the
        # December 404 fails the whole request.
        result = self.call(december_404, "2026-11-20", "2026-12-04")
        self.assertEqual(
            (result["ok"], result["error_type"]), (False, "fetch_failed"))
