import unittest
from pathlib import Path

from eval_checks import LEVEL_SERIES, UNAVAILABLE, parse_tables
from eval_scenarios import SCENARIOS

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

    def test_s1_pins_are_the_hand_checked_brief(self):
        brief = (RUNS / "2026-12-18_20261220T172506Z.md").read_text(
            encoding="utf-8")
        self.assertEqual(by_name()["S1"].pins, parse_tables(brief))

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
