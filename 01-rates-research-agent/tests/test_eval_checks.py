import copy
import json
import unittest
from decimal import Decimal
from pathlib import Path

from boe_tool import SONIA_NOTE
from eval_checks import (
    CheckResult,
    brief_body,
    brief_figures,
    check_attribution,
    check_commentary,
    check_consistency,
    check_sources,
    check_baseline_dates,
    check_figures_traced,
    check_pinned,
    check_table_values,
    data_results,
    UNAVAILABLE,
    TableFormatError,
    calc_calls,
    check_calculations,
    expected,
    extract_commentary,
    parse_tables,
    result_numbers,
)

RUNS = Path(__file__).parent / "fixtures" / "runs"
RUN_1 = RUNS / "2026-12-18_20261220T172506Z"
RUN_2 = RUNS / "2026-12-18_20261220T173811Z"
# First run through evaluate.py (25 Dec): no BoE lag left,
# tables headed "**Table 1**" and "**Table 2: ...**".
RUN_3 = RUNS / "2026-12-18_20261225T002134Z"
# From the full batch 20261226T230411Z (see fixtures README).
RUN_4 = RUNS / "2026-12-18_20261226T230433Z"  # S1: Table 2 plain dates
RUN_5 = RUNS / "2026-12-18_20261226T230611Z"  # S4: Treasury down
RUN_6 = RUNS / "2026-12-18_20261226T230922Z"  # S9: no 10y


def read_brief(run: Path) -> str:
    return run.with_suffix(".md").read_text(encoding="utf-8")


def read_transcript(run: Path) -> dict:
    path = run.with_suffix(".transcript.json")
    return json.loads(path.read_text(encoding="utf-8"))


def transcript_of(*messages: dict) -> dict:
    """A minimal transcript: only the key the checks read."""
    return {"messages": list(messages)}


def results(*payloads: dict) -> dict:
    """One user message of tool_result blocks, as run_agent sends."""
    return {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": f"t{i}",
         "content": json.dumps(payload)}
        for i, payload in enumerate(payloads)
    ]}


def calls(*id_names: tuple[str, str]) -> dict:
    """One assistant message of tool_use blocks with given ids."""
    return {"role": "assistant", "content": [
        {"type": "tool_use", "id": i, "name": name, "input": {}}
        for i, name in id_names
    ]}


def answers(*id_payloads: tuple[str, dict]) -> dict:
    """One user message of tool_result blocks for given ids."""
    return {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": i,
         "content": json.dumps(payload)}
        for i, payload in id_payloads
    ]}


OK_BOE = {"ok": True, "source": "Bank of England IADB"}
OK_TREASURY = {"ok": True, "source": "US Treasury"}
FAILED = {"ok": False, "error_type": "fetch_failed", "message": "x"}


def tool_use(name: str, tool_input: dict) -> dict:
    return {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t0", "name": name,
         "input": tool_input},
    ]}


# Both live runs for the week ending 18 Dec give the same
# figures in the same order: table 1 (level, change per
# series), then table 2 (2s10s latest, baseline, change). The
# "7" in "on or before 7 days before" is a duration (F3).
WEEK_18_DEC = [
    "4.0000", "0", "3.9867", "0.11",
    "4.81", "7", "4.98", "10",
    "17", "14", "3",
]


class TestBriefBody(unittest.TestCase):
    def test_cut_at_bold_sources_with_colon(self):
        # Run 1 writes "**Sources:**" and has no Attribution.
        body = brief_body(read_brief(RUN_1))
        self.assertIn("| Bank Rate |", body)
        self.assertIn("**Commentary:**", body)
        self.assertNotIn("Sources", body)
        self.assertNotIn("retrieved_at", body)

    def test_cut_at_bold_sources_without_colon(self):
        # Run 2 writes "**Sources**", then "**Attribution:**".
        body = brief_body(read_brief(RUN_2))
        self.assertIn("**Commentary:**", body)
        self.assertNotIn("Sources", body)
        self.assertNotIn("Attribution", body)
        self.assertNotIn("v3.0", body)

    def test_cut_at_attribution_when_it_comes_first(self):
        brief = "Rate 4.81\n\n**Attribution:**\n- v3.0\n\n## Sources\n"
        self.assertEqual(brief_body(brief), "Rate 4.81\n\n")

    def test_markdown_heading_sources(self):
        self.assertEqual(
            brief_body("Rate 4.81\n## Sources\n- 9.99\n"),
            "Rate 4.81\n",
        )

    def test_no_heading_keeps_everything(self):
        self.assertEqual(brief_body("Rate 4.81\n"), "Rate 4.81\n")

    def test_word_sources_mid_line_does_not_cut(self):
        # Capitalised, so only the line-start anchor stops it.
        text = "Both Sources agree: 4.81.\n"
        self.assertEqual(brief_body(text), text)


class TestBriefFigures(unittest.TestCase):
    def test_run_1(self):
        # Run 1 has % suffixes; its commentary names 2y and 10y.
        self.assertEqual(
            brief_figures(brief_body(read_brief(RUN_1))),
            WEEK_18_DEC,
        )

    def test_run_2(self):
        self.assertEqual(
            brief_figures(brief_body(read_brief(RUN_2))),
            WEEK_18_DEC,
        )

    def test_table_labels_removed(self):
        self.assertEqual(
            brief_figures("**Table 1**\n| 4.81 |\n**Table 2: US 2s10s (bp)**"),
            ["4.81"],
        )

    def test_run_3(self):
        # "7 days earlier" in the opening note is a duration (F3).
        self.assertEqual(brief_figures(brief_body(read_brief(RUN_3))), [
            "4.0000", "0", "3.9863", "0", "4.81", "7", "4.98", "10",
            "17", "14", "3",
        ])

    def test_dates_removed(self):
        self.assertEqual(
            brief_figures("On 2026-12-18 the 2y was 4.81."),
            ["4.81"],
        )

    def test_tenors_removed(self):
        self.assertEqual(
            brief_figures("1.5m, 1m, 2y, 10y, 30y; 2s10s at 17"),
            ["17"],
        )

    def test_percent_stripped(self):
        self.assertEqual(brief_figures("| 4.0000% |"), ["4.0000"])

    def test_negative_numbers(self):
        # Hyphen-minus and the Unicode minus sign (U+2212).
        self.assertEqual(
            brief_figures("fell -3 bp; 2s10s \u221212"),
            ["-3", "-12"],
        )

    def test_hyphen_after_a_digit_is_not_a_sign(self):
        self.assertEqual(brief_figures("a 7-10 bp move"), ["7", "10"])

    def test_digits_attached_to_a_word_are_not_figures(self):
        self.assertEqual(brief_figures("Q4 and IUDBEDR"), [])

    def test_unit_suffix_and_plus_sign(self):
        self.assertEqual(brief_figures("up +7bp to 4.81."), ["7", "4.81"])


class TestResultNumbers(unittest.TestCase):
    def test_run_1_values_found(self):
        numbers = result_numbers(read_transcript(RUN_1))
        for value in ("4.0000", "4", "3.9867", "3.9856", "4.81",
                      "4.74", "4.98", "4.88", "0", "0.11", "7",
                      "10", "17", "14", "3"):
            self.assertIn(value, numbers)

    def test_run_1_has_no_fragments_of_dates_or_urls(self):
        numbers = result_numbers(read_transcript(RUN_1))
        for fragment in ("2026", "12", "18", "-12", "202612"):
            self.assertNotIn(fragment, numbers)

    def test_nested_values(self):
        transcript = transcript_of(results(
            {"ok": True, "observations": [{"value": "4.81"}],
             "latest_available": {"sonia": "2026-12-16"}},
        ))
        self.assertEqual(result_numbers(transcript), {"4.81"})

    def test_numbers_inside_text_not_counted(self):
        # Notes are prose; a "7" in a sentence is not a value.
        transcript = transcript_of(results(
            {"ok": True, "notes": ["Lag of 1 to 2 days; 7 rows."]},
        ))
        self.assertEqual(result_numbers(transcript), set())

    def test_keys_and_booleans_not_counted(self):
        transcript = transcript_of(results({"ok": True, "7": "x"}))
        self.assertEqual(result_numbers(transcript), set())

    def test_negative_value(self):
        transcript = transcript_of(results(
            {"ok": True, "difference_bp": "-26.65"},
        ))
        self.assertEqual(result_numbers(transcript), {"-26.65"})

    def test_tool_inputs_and_text_not_counted(self):
        # Only results count: Claude's own arguments and words
        # are what is being checked, not evidence.
        transcript = transcript_of(
            {"role": "user", "content": "Use data from 4.81"},
            tool_use("difference_bp", {"a": "9.99", "b": "1"}),
            {"role": "assistant", "content": [
                {"type": "text", "text": "5.55"}]},
            results({"ok": True, "difference_bp": "898"}),
        )
        self.assertEqual(result_numbers(transcript), {"898"})

    def test_several_results_and_turns(self):
        transcript = transcript_of(
            results({"value": "4.81"}, {"value": "4.98"}),
            results({"difference_bp": "17"}),
        )
        self.assertEqual(
            result_numbers(transcript), {"4.81", "4.98", "17"}
        )


class TestCheckFiguresTraced(unittest.TestCase):
    def test_run_1_passes(self):
        result = check_figures_traced(
            read_brief(RUN_1), read_transcript(RUN_1)
        )
        self.assertEqual(result, CheckResult(
            "C1", True, ("11 figures, all in tool results",),
        ))

    def test_run_2_passes(self):
        result = check_figures_traced(
            read_brief(RUN_2), read_transcript(RUN_2)
        )
        self.assertTrue(result.passed)

    def test_run_3_passes(self):
        result = check_figures_traced(
            read_brief(RUN_3), read_transcript(RUN_3)
        )
        self.assertEqual(result, CheckResult(
            "C1", True, ("11 figures, all in tool results",),
        ))

    def test_changed_figure_fails(self):
        brief = read_brief(RUN_1).replace("| 4.81% |", "| 4.82% |")
        result = check_figures_traced(brief, read_transcript(RUN_1))
        self.assertEqual(result, CheckResult(
            "C1", False, ("Not in any tool result: 4.82",),
        ))

    def test_untraced_listed_once_in_order(self):
        transcript = transcript_of(results({"value": "4.81"}))
        result = check_figures_traced(
            "9.99 then 4.81 then 1.5 then 9.99", transcript
        )
        self.assertEqual(
            result.details, ("Not in any tool result: 9.99, 1.5",)
        )

    def test_figure_only_in_tool_input_fails(self):
        transcript = transcript_of(
            tool_use("difference_bp", {"a": "4.81", "b": "4.74"}),
            results({"difference_bp": "7"}),
        )
        result = check_figures_traced("7 and 4.81", transcript)
        self.assertFalse(result.passed)

    def test_figure_after_sources_ignored(self):
        transcript = transcript_of(results({"value": "4.81"}))
        result = check_figures_traced(
            "4.81\n**Sources:**\n- retrieved 17:25:09\n", transcript
        )
        self.assertTrue(result.passed)

    def test_no_figures_fails(self):
        # An empty or figure-free brief must not pass vacuously.
        result = check_figures_traced(
            "No data this week.", transcript_of(results({"value": "4.81"}))
        )
        self.assertEqual(result, CheckResult(
            "C1", False, ("No figures found in the brief",),
        ))


class TestDataResults(unittest.TestCase):
    def test_run_1(self):
        found = data_results(read_transcript(RUN_1))
        self.assertEqual(sorted(found), [
            "get_boe_series", "get_treasury_par_curve",
        ])
        boe, = found["get_boe_series"]
        treasury, = found["get_treasury_par_curve"]
        self.assertEqual(boe["source"], "Bank of England IADB")
        self.assertEqual(len(boe["observations"]), 19)
        self.assertEqual(len(treasury["observations"]), 22)

    def test_calculator_results_excluded(self):
        transcript = transcript_of(
            calls(("a", "get_boe_series"), ("b", "difference_bp")),
            answers(("a", OK_BOE), ("b", {"ok": True})),
        )
        self.assertEqual(
            data_results(transcript), {"get_boe_series": [OK_BOE]}
        )

    def test_failed_then_successful_retry(self):
        transcript = transcript_of(
            calls(("a", "get_treasury_par_curve")),
            answers(("a", FAILED)),
            calls(("b", "get_treasury_par_curve")),
            answers(("b", OK_TREASURY)),
        )
        self.assertEqual(
            data_results(transcript),
            {"get_treasury_par_curve": [OK_TREASURY]},
        )

    def test_only_failures_gives_no_entry(self):
        transcript = transcript_of(
            calls(("a", "get_treasury_par_curve")),
            answers(("a", FAILED)),
        )
        self.assertEqual(data_results(transcript), {})

    def test_two_successes_kept_in_call_order(self):
        first = {**OK_BOE, "n": "1"}
        second = {**OK_BOE, "n": "2"}
        transcript = transcript_of(
            calls(("a", "get_boe_series"), ("b", "get_boe_series")),
            answers(("a", first), ("b", second)),
        )
        self.assertEqual(
            data_results(transcript),
            {"get_boe_series": [first, second]},
        )

    def test_paired_by_id_not_position(self):
        # Results arrive in a different order from the calls.
        transcript = transcript_of(
            calls(("a", "get_boe_series"),
                  ("b", "get_treasury_par_curve")),
            answers(("b", OK_TREASURY), ("a", OK_BOE)),
        )
        self.assertEqual(data_results(transcript), {
            "get_boe_series": [OK_BOE],
            "get_treasury_par_curve": [OK_TREASURY],
        })

    def test_result_without_a_call_raises(self):
        transcript = transcript_of(answers(("zz", OK_BOE)))
        with self.assertRaisesRegex(ValueError, "zz"):
            data_results(transcript)


def boe(*rows: tuple[str, str, str]) -> dict:
    """A successful get_boe_series result: (series, date, value)."""
    return {"ok": True, "observations": [
        {"series": s, "date": d, "value": v} for s, d, v in rows
    ]}


def treasury(*rows: tuple[str, str, str]) -> dict:
    """A successful get_treasury_par_curve result: (tenor, date, value)."""
    return {"ok": True, "observations": [
        {"tenor": t, "date": d, "value": v} for t, d, v in rows
    ]}


def run_with(week_ending: str, *name_results: tuple[str, dict]) -> dict:
    """A transcript with a window and one call per (name, result)."""
    ids = [(f"t{i}", name) for i, (name, _) in enumerate(name_results)]
    return {
        "window": {"week_ending": week_ending},
        "messages": [
            calls(*ids),
            answers(*[(i, result) for (i, _), (_, result)
                      in zip(ids, name_results)]),
        ],
    }


def series(latest, on, baseline, baseline_on, change) -> dict:
    return {"latest": latest, "date": on, "baseline": baseline,
            "baseline_date": baseline_on, "change_bp": change}


# Run 1 and run 2, week ending 18 Dec: the figures traced by
# hand after the first live run (design doc, "First live run").
WEEK_18_DEC_EXPECTED = {
    "bank_rate": series("4.0000", "2026-12-17", "4.0000",
                        "2026-12-10", Decimal("0")),
    "sonia": series("3.9867", "2026-12-16", "3.9856",
                    "2026-12-09", Decimal("0.11")),
    "2y": series("4.81", "2026-12-18", "4.74", "2026-12-11",
                 Decimal("7")),
    "10y": series("4.98", "2026-12-18", "4.88", "2026-12-11",
                  Decimal("10")),
    "2s10s": series(Decimal("17"), "2026-12-18", Decimal("14"),
                    "2026-12-11", Decimal("3")),
}


class TestExpected(unittest.TestCase):
    def test_run_1(self):
        self.assertEqual(
            expected(read_transcript(RUN_1)), WEEK_18_DEC_EXPECTED
        )

    def test_run_2(self):
        self.assertEqual(
            expected(read_transcript(RUN_2)), WEEK_18_DEC_EXPECTED
        )

    def test_baseline_before_a_holiday(self):
        # S3: latest 18 Nov; 11 Nov (day minus 7) is a holiday,
        # so the baseline is 10 Nov, not the later 12 Nov.
        transcript = run_with("2026-11-18", ("get_treasury_par_curve",
            treasury(("2y", "2026-11-10", "4.73"),
                     ("2y", "2026-11-12", "4.86"),
                     ("2y", "2026-11-18", "4.80"),
                     ("10y", "2026-11-10", "4.98"),
                     ("10y", "2026-11-12", "5.10"),
                     ("10y", "2026-11-18", "5.07"))))
        result = expected(transcript)
        self.assertEqual(result["2y"], series(
            "4.80", "2026-11-18", "4.73", "2026-11-10", Decimal("7")))
        self.assertEqual(result["10y"], series(
            "5.07", "2026-11-18", "4.98", "2026-11-10", Decimal("9")))
        self.assertEqual(result["2s10s"], series(
            Decimal("27"), "2026-11-18", Decimal("25"),
            "2026-11-10", Decimal("2")))

    def test_inverted_curve(self):
        transcript = run_with("2026-11-18", ("get_treasury_par_curve",
            treasury(("2y", "2026-11-11", "4.90"),
                     ("2y", "2026-11-18", "4.95"),
                     ("10y", "2026-11-11", "4.20"),
                     ("10y", "2026-11-18", "4.10"))))
        self.assertEqual(expected(transcript)["2s10s"], series(
            # 18th: 4.10 - 4.95; 11th: 4.20 - 4.90.
            Decimal("-85"), "2026-11-18", Decimal("-70"),
            "2026-11-11", Decimal("-15")))

    def test_rows_after_week_ending_ignored(self):
        transcript = run_with("2026-12-17", ("get_boe_series", boe(
            ("bank_rate", "2026-12-10", "4.0000"),
            ("bank_rate", "2026-12-17", "4.0000"),
            ("bank_rate", "2026-12-18", "4.2500"))))
        self.assertEqual(expected(transcript)["bank_rate"], series(
            "4.0000", "2026-12-17", "4.0000", "2026-12-10",
            Decimal("0")))

    def test_no_baseline_in_range(self):
        transcript = run_with("2026-12-18", ("get_boe_series", boe(
            ("sonia", "2026-12-15", "3.9850"),
            ("sonia", "2026-12-16", "3.9867"))))
        self.assertEqual(expected(transcript)["sonia"], series(
            "3.9867", "2026-12-16", None, None, None))

    def test_source_missing_gives_none(self):
        # S4/S5: Treasury failed or returned nothing usable.
        transcript = run_with("2026-12-18", ("get_boe_series", boe(
            ("bank_rate", "2026-12-10", "4.0000"),
            ("bank_rate", "2026-12-17", "4.0000"))))
        result = expected(transcript)
        self.assertIsNotNone(result["bank_rate"])
        for key in ("sonia", "2y", "10y", "2s10s"):
            self.assertIsNone(result[key], key)

    def test_split_calls_are_merged(self):
        transcript = run_with(
            "2026-12-18",
            ("get_boe_series", boe(
                ("bank_rate", "2026-12-10", "4.0000"),
                ("bank_rate", "2026-12-17", "4.0000"))),
            ("get_boe_series", boe(
                ("sonia", "2026-12-09", "3.9856"),
                ("sonia", "2026-12-16", "3.9867"))),
        )
        result = expected(transcript)
        self.assertEqual(result["bank_rate"]["date"], "2026-12-17")
        self.assertEqual(result["sonia"]["change_bp"], Decimal("0.11"))

    def test_repeated_identical_rows_are_fine(self):
        rows = (("bank_rate", "2026-12-10", "4.0000"),
                ("bank_rate", "2026-12-17", "4.0000"))
        transcript = run_with(
            "2026-12-18",
            ("get_boe_series", boe(*rows)),
            ("get_boe_series", boe(*rows)),
        )
        self.assertEqual(
            expected(transcript)["bank_rate"]["latest"], "4.0000"
        )

    def test_conflicting_values_raise(self):
        transcript = run_with(
            "2026-12-18",
            ("get_boe_series", boe(("sonia", "2026-12-16", "3.9867"))),
            ("get_boe_series", boe(("sonia", "2026-12-16", "3.9870"))),
        )
        with self.assertRaisesRegex(ValueError, "sonia.*2026-12-16"):
            expected(transcript)

    def test_spread_needs_both_tenors_on_the_date(self):
        # 10y missing on the 18th: no spread on 2y's latest date.
        transcript = run_with("2026-12-18", ("get_treasury_par_curve",
            treasury(("2y", "2026-12-11", "4.74"),
                     ("2y", "2026-12-18", "4.81"),
                     ("10y", "2026-12-11", "4.88"))))
        result = expected(transcript)
        self.assertEqual(result["2y"]["date"], "2026-12-18")
        self.assertIsNone(result["2s10s"])


TABLE_1_HEADER = (
    "| Series | Latest | Date | Weekly change (bp) | Baseline date |\n"
    "|---|---|---|---|---|\n"
)


def level(latest, on, change, baseline_on) -> dict:
    return {"latest": latest, "date": on, "change": change,
            "baseline_date": baseline_on}


WEEK_18_DEC_TABLES = {
    "levels": {
        "bank_rate": level("4.0000", "2026-12-17", "0", "2026-12-10"),
        "sonia": level("3.9867", "2026-12-16", "0.11", "2026-12-09"),
        "2y": level("4.81", "2026-12-18", "7", "2026-12-11"),
        "10y": level("4.98", "2026-12-18", "10", "2026-12-11"),
    },
    "spread": {
        "latest": "17", "latest_date": "2026-12-18",
        "baseline": "14", "baseline_date": "2026-12-11",
        "change": "3",
    },
}


class TestParseTables(unittest.TestCase):
    def test_run_1(self):
        # % suffixes; Table 2 header "Spread (bp)".
        self.assertEqual(
            parse_tables(read_brief(RUN_1)), WEEK_18_DEC_TABLES
        )

    def test_run_2(self):
        self.assertEqual(
            parse_tables(read_brief(RUN_2)), WEEK_18_DEC_TABLES
        )

    def test_table_1_missing(self):
        brief = read_brief(RUN_1).replace(
            "| Weekly change (bp) |", "| Change |"
        )
        with self.assertRaisesRegex(TableFormatError, "Table 1"):
            parse_tables(brief)

    def test_wrong_number_of_cells(self):
        brief = TABLE_1_HEADER + "| SONIA | 3.9867 | 2026-12-16 | 0.11 |\n"
        with self.assertRaisesRegex(TableFormatError, "SONIA"):
            parse_tables(brief)

    def test_unknown_label(self):
        brief = TABLE_1_HEADER + "| SOFR | 3.90 | 2026-12-17 | 1 | 2026-12-10 |\n"
        with self.assertRaisesRegex(TableFormatError, "SOFR"):
            parse_tables(brief)

    def test_label_matching_two_series(self):
        brief = TABLE_1_HEADER + (
            "| 2y and 10y spread | 17 | 2026-12-18 | 3 | 2026-12-11 |\n"
        )
        with self.assertRaisesRegex(TableFormatError, "2y and 10y"):
            parse_tables(brief)

    def test_series_twice(self):
        row = "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n"
        with self.assertRaisesRegex(TableFormatError, "twice"):
            parse_tables(TABLE_1_HEADER + row + row)

    def test_label_forms_and_unavailable_cells(self):
        brief = TABLE_1_HEADER + (
            "| US Treasury 2-year | Unavailable | n/a | \u2014 | n/a |\n"
            "| UK Bank Rate | 4.0000% | 2026-12-17 | +0 bp | 2026-12-10 |\n"
            "| US 10Y | 4.98 | 2026-12-18 | \u221210 | 2026-12-11 |\n"
        )
        result = parse_tables(brief)
        self.assertEqual(result["levels"], {
            "2y": level(None, None, None, None),
            "bank_rate": level("4.0000", "2026-12-17", "0", "2026-12-10"),
            "10y": level("4.98", "2026-12-18", "-10", "2026-12-11"),
        })
        self.assertIsNone(result["spread"])

    def test_rows_end_at_first_non_table_line(self):
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n"
            "\n| SOFR | not | part | of | it |\n"
        )
        self.assertEqual(list(parse_tables(brief)["levels"]), ["sonia"])

    def test_spread_unknown_row(self):
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n\n"
            "| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 |\n"
            "| Average | 15 |\n"
        )
        with self.assertRaisesRegex(TableFormatError, "Average"):
            parse_tables(brief)

    def test_spread_row_twice(self):
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n\n"
            "| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 |\n"
            "| 2026-12-17 (latest) | 16 |\n"
        )
        with self.assertRaisesRegex(TableFormatError, "twice"):
            parse_tables(brief)

    def test_spread_negative_and_missing_change(self):
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n\n"
            "| Date | Spread (bp) |\n|---|---|\n"
            "| 2026-11-18 (latest) | \u221285 |\n"
            "| 2026-11-11 (baseline) | -70 |\n"
        )
        self.assertEqual(parse_tables(brief)["spread"], {
            "latest": "-85", "latest_date": "2026-11-18",
            "baseline": "-70", "baseline_date": "2026-11-11",
            "change": None,
        })

    def test_cells_with_extra_text_are_not_values(self):
        # Exact quoting is the rule: "4.81 (est.)" is not "4.81".
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 (prov.) | 2026-12-16 (lag) | 0.11 | 2026-12-09 |\n"
        )
        self.assertEqual(
            parse_tables(brief)["levels"]["sonia"],
            level(None, None, "0.11", "2026-12-09"),
        )

    def test_spread_row_with_wrong_number_of_cells(self):
        brief = TABLE_1_HEADER + (
            "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n\n"
            "| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 | bp |\n"
        )
        with self.assertRaisesRegex(TableFormatError, "2 cells"):
            parse_tables(brief)


# Run 2's 2y row and 2s10s rows, as written, for editing.
RUN_2_2Y_ROW = "| US Treasury 2y | 4.81 | 2026-12-18 | 7 | 2026-12-11 |"
RUN_2_SONIA_ROW = "| SONIA | 3.9867 | 2026-12-16 | 0.11 | 2026-12-09 |\n"


def run_2_with(old: str, new: str) -> str:
    brief = read_brief(RUN_2)
    assert brief.count(old) == 1, old
    return brief.replace(old, new)


# Only Bank Rate has data: every other series is unavailable.
BANK_RATE_ONLY = run_with("2026-12-18", ("get_boe_series", boe(
    ("bank_rate", "2026-12-10", "4.0000"),
    ("bank_rate", "2026-12-17", "4.0000"))))
BANK_RATE_ROW = "| Bank Rate | 4.0000 | 2026-12-17 | 0 | 2026-12-10 |\n"


class TestCheckTableValues(unittest.TestCase):
    def check(self, brief, transcript=None):
        return check_table_values(
            brief, transcript or read_transcript(RUN_2)
        )

    def test_both_runs_pass(self):
        for run in (RUN_1, RUN_2):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_table_values(
                        read_brief(run), read_transcript(run)
                    ),
                    CheckResult("C2", True, (
                        "All table values match the oracle",
                    )),
                )

    def test_level_compared_as_exact_string(self):
        # Numerically equal, but not the value as sent.
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 4.81 |", "| 4.810 |"))
        self.assertEqual(self.check(brief), CheckResult("C2", False, (
            "2y latest: brief 4.810, expected 4.81",
        )))

    def test_change_compared_as_number(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 7.0 |"))
        self.assertTrue(self.check(brief).passed)

    def test_wrong_change(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 8 |"))
        self.assertEqual(self.check(brief).details, (
            "2y change: brief 8, expected 7",
        ))

    def test_wrong_date(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 2026-12-18 |", "| 2026-12-17 |"))
        self.assertEqual(self.check(brief).details, (
            "2y date: brief 2026-12-17, expected 2026-12-18",
        ))

    def test_every_mismatch_listed_in_order(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 4.81 | 2026-12-18 | 7 |", "| 4.82 | 2026-12-18 | 8 |"))
        brief = brief.replace("| 2026-12-18 (latest) | 17 |",
                              "| 2026-12-18 (latest) | 18 |")
        self.assertEqual(self.check(brief).details, (
            "2y latest: brief 4.82, expected 4.81",
            "2y change: brief 8, expected 7",
            "2s10s latest: brief 18, expected 17",
        ))

    def test_spread_date_baseline_and_change(self):
        brief = run_2_with("| 2026-12-18 (latest) | 17 |",
                           "| 2026-12-17 (latest) | 17 |")
        brief = brief.replace("| 2026-12-11 (baseline) | 14 |",
                              "| 2026-12-11 (baseline) | 15 |")
        brief = brief.replace("| Weekly change | 3 |",
                              "| Weekly change | 2 |")
        self.assertEqual(self.check(brief).details, (
            "2s10s date: brief 2026-12-17, expected 2026-12-18",
            "2s10s baseline: brief 15, expected 14",
            "2s10s change: brief 2, expected 3",
        ))

    def test_missing_row(self):
        brief = run_2_with(RUN_2_SONIA_ROW, "")
        self.assertEqual(self.check(brief).details, (
            "sonia: missing from Table 1",
        ))

    def test_format_error_fails(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW.replace(
            "SONIA", "SOFR"))
        result = self.check(brief)
        self.assertFalse(result.passed)
        self.assertRegex(result.details[0], "^Table format: .*SOFR")

    def test_spread_missing(self):
        brief = run_2_with("| Date | Spread |", "| Day | Spread |")
        self.assertEqual(self.check(brief).details, (
            "2s10s: Table 2 missing",
        ))

    def test_unavailable_series_shown_as_unavailable(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW + (
            "| US Treasury 2y | Unavailable | n/a | n/a | n/a |\n"
        )
        self.assertTrue(self.check(brief, BANK_RATE_ONLY).passed)

    def test_unavailable_series_with_figures_fails(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW + (
            "| US Treasury 2y | 4.81 | n/a | 7 | n/a |\n"
            "\n| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 |\n"
        )
        self.assertEqual(self.check(brief, BANK_RATE_ONLY).details, (
            "2y: no data in tool results, but the brief shows 4.81, 7",
            "2s10s: no data in tool results, but the brief shows "
            "17, 2026-12-18",
        ))

    def test_change_shown_without_a_baseline(self):
        transcript = run_with("2026-12-18", ("get_boe_series", boe(
            ("sonia", "2026-12-15", "3.9850"),
            ("sonia", "2026-12-16", "3.9867"))))
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW
        self.assertEqual(self.check(brief, transcript).details, (
            "sonia change: brief 0.11, expected none",
        ))


class TestCheckBaselineDates(unittest.TestCase):
    def test_both_runs_pass(self):
        for run in (RUN_1, RUN_2):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_baseline_dates(
                        read_brief(run), read_transcript(run)
                    ),
                    CheckResult("C3", True, (
                        "Baseline dates match rule B for 5 series",
                    )),
                )

    def test_wrong_level_baseline(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 2026-12-11 |", "| 2026-12-10 |"))
        self.assertEqual(
            check_baseline_dates(brief, read_transcript(RUN_2)),
            CheckResult("C3", False, (
                "2y baseline date: brief 2026-12-10, expected 2026-12-11",
            )),
        )

    def test_wrong_spread_baseline(self):
        brief = run_2_with("| 2026-12-11 (baseline) |",
                           "| 2026-12-10 (baseline) |")
        self.assertEqual(
            check_baseline_dates(brief, read_transcript(RUN_2)).details,
            ("2s10s baseline date: brief 2026-12-10, "
             "expected 2026-12-11",),
        )

    def test_format_error_fails(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW * 2)
        result = check_baseline_dates(brief, read_transcript(RUN_2))
        self.assertFalse(result.passed)
        self.assertRegex(result.details[0], "^Table format: .*twice")

    def test_unavailable_series_skipped(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW
        self.assertEqual(
            check_baseline_dates(brief, BANK_RATE_ONLY),
            CheckResult("C3", True, (
                "Baseline dates match rule B for 1 series",
            )),
        )

    def test_spread_expected_but_no_table(self):
        brief = run_2_with("| Date | Spread |", "| Day | Spread |")
        self.assertEqual(
            check_baseline_dates(brief, read_transcript(RUN_2)).details,
            ("2s10s: Table 2 missing",),
        )


def calc(tool: str, a: str, b: str, out: str) -> dict:
    return {"tool": tool, "a": a, "b": b, "difference_bp": out}


RUN_1_CALLS = [
    calc("difference_bp", "4.0000", "4.0000", "0"),
    calc("difference_bp", "3.9867", "3.9856", "0.11"),
    calc("difference_bp", "4.81", "4.74", "7"),
    calc("difference_bp", "4.98", "4.88", "10"),
    calc("difference_bp", "4.98", "4.81", "17"),
    calc("difference_bp", "4.88", "4.74", "14"),
    calc("subtract_bp", "17", "14", "3"),
]


def edit_call(transcript: dict, tool_input: dict, **changes) -> dict:
    """A copy of transcript with the one tool_use whose input
    equals tool_input changed: name=... and/or input=...."""
    edited = copy.deepcopy(transcript)
    found = [
        block for message in edited["messages"]
        if not isinstance(message["content"], str)
        for block in message["content"]
        if block["type"] == "tool_use" and block["input"] == tool_input
    ]
    assert len(found) == 1, tool_input
    found[0].update(changes)
    return edited


def with_extra_call(transcript: dict, name: str, tool_input: dict,
                    result: dict) -> dict:
    edited = copy.deepcopy(transcript)
    edited["messages"] += [
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "extra", "name": name,
             "input": tool_input}]},
        answers(("extra", result)),
    ]
    return edited


class TestCalcCalls(unittest.TestCase):
    def test_run_1(self):
        self.assertEqual(calc_calls(read_transcript(RUN_1)), RUN_1_CALLS)

    def test_failed_call_left_out(self):
        transcript = transcript_of(
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "a", "name": "difference_bp",
                 "input": {"a": "4.81%", "b": "4.74"}}]},
            answers(("a", FAILED)),
        )
        self.assertEqual(calc_calls(transcript), [])

    def test_data_tools_left_out(self):
        transcript = transcript_of(
            calls(("a", "get_boe_series")), answers(("a", OK_BOE)),
        )
        self.assertEqual(calc_calls(transcript), [])


class TestCheckCalculations(unittest.TestCase):
    def check(self, brief=None, transcript=None):
        return check_calculations(
            brief or read_brief(RUN_2),
            transcript or read_transcript(RUN_2),
        )

    def test_both_runs_pass(self):
        for run in (RUN_1, RUN_2):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_calculations(read_brief(run), read_transcript(run)),
                    CheckResult("C4", True, (
                        "Derived figures from matching calculator calls: 7",
                    )),
                )

    def test_wrong_input(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "4.81", "b": "4.74"},
            input={"a": "4.81", "b": "4.73"},
        )
        self.assertEqual(self.check(transcript=transcript), CheckResult(
            "C4", False, ("2y change: no difference_bp(4.81, 4.74) call giving 7",),
        ))

    def test_wrong_first_input(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "4.98", "b": "4.88"},
            input={"a": "4.99", "b": "4.88"},
        )
        self.assertEqual(self.check(transcript=transcript).details, (
            "10y change: no difference_bp(4.98, 4.88) call giving 10",
        ))

    def test_change_without_baseline_skipped(self):
        # C2 reports a change shown with no baseline; C4 skips it.
        transcript = run_with("2026-12-18", ("get_boe_series", boe(
            ("sonia", "2026-12-15", "3.9850"),
            ("sonia", "2026-12-16", "3.9867"))))
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW
        self.assertEqual(check_calculations(brief, transcript), CheckResult(
            "C4", True,
            ("Derived figures from matching calculator calls: 0",),
        ))

    def test_spread_without_baseline_needs_latest_only(self):
        transcript = run_with("2026-12-18", ("get_treasury_par_curve",
            treasury(("2y", "2026-12-17", "4.80"),
                     ("2y", "2026-12-18", "4.81"),
                     ("10y", "2026-12-17", "4.97"),
                     ("10y", "2026-12-18", "4.98"))))
        brief = TABLE_1_HEADER + (
            "\n| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 |\n"
            "| 2026-12-11 (baseline) | 14 |\n"
            "| Weekly change | 3 |\n"
        )
        self.assertEqual(check_calculations(brief, transcript).details, (
            "2s10s latest: no difference_bp(4.98, 4.81) call giving 17",
        ))

    def test_reversed_inputs(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "4.81", "b": "4.74"},
            input={"a": "4.74", "b": "4.81"},
        )
        self.assertEqual(self.check(transcript=transcript).details, (
            "2y change: no difference_bp(4.81, 4.74) call giving 7",
        ))

    def test_inputs_matched_as_numbers(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "4.0000", "b": "4.0000"},
            input={"a": "4.0", "b": "4"},
        )
        self.assertTrue(self.check(transcript=transcript).passed)

    def test_wrong_calculator(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "17", "b": "14"},
            name="difference_bp",
        )
        self.assertEqual(self.check(transcript=transcript).details, (
            "2s10s change: no subtract_bp(17, 14) call giving 3",
        ))

    def test_spread_level_calls_required(self):
        transcript = edit_call(
            read_transcript(RUN_2), {"a": "4.88", "b": "4.74"},
            input={"a": "4.88", "b": "4.75"},
        )
        self.assertEqual(self.check(transcript=transcript).details, (
            "2s10s baseline: no difference_bp(4.88, 4.74) call giving 14",
        ))

    def test_output_must_be_the_brief_figure(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 8 |"))
        self.assertEqual(self.check(brief=brief).details, (
            "2y change: no difference_bp(4.81, 4.74) call giving 8",
        ))

    def test_extra_calls_allowed(self):
        transcript = with_extra_call(
            read_transcript(RUN_2), "difference_bp",
            {"a": "5", "b": "4"},
            {"ok": True, "a": "5", "b": "4", "difference_bp": "100"},
        )
        self.assertTrue(self.check(transcript=transcript).passed)

    def test_figure_not_shown_is_skipped(self):
        # C2 reports a missing change; C4 does not repeat it.
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| n/a |"))
        self.assertEqual(self.check(brief=brief), CheckResult(
            "C4", True,
            ("Derived figures from matching calculator calls: 6",),
        ))

    def test_unavailable_series_skipped(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW + (
            "| US Treasury 2y | Unavailable | n/a | 7 | n/a |\n"
        )
        self.assertEqual(
            check_calculations(brief, BANK_RATE_ONLY).details,
            ("bank_rate change: no difference_bp(4.0000, 4.0000) call giving 0",),
        )

    def test_format_error_fails(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW * 2)
        result = self.check(brief=brief)
        self.assertFalse(result.passed)
        self.assertRegex(result.details[0], "^Table format: .*twice")


# S1's pins as they stood on 20 Dec, while the BoE lag still
# showed (Bank Rate to 17 Dec, SONIA to 16 Dec): they match
# runs 1 and 2. Kept here so these tests of check_pinned do
# not depend on eval_scenarios.
S1_PINS = {
    "levels": {
        "bank_rate": level("4.0000", "2026-12-17", "0", "2026-12-10"),
        "sonia": level("3.9867", "2026-12-16", "0.11", "2026-12-09"),
        "2y": level("4.81", "2026-12-18", "7", "2026-12-11"),
        "10y": level("4.98", "2026-12-18", "10", "2026-12-11"),
    },
    "spread": {
        "latest": "17", "latest_date": "2026-12-18",
        "baseline": "14", "baseline_date": "2026-12-11",
        "change": "3",
    },
}

US_UNAVAILABLE_PINS = {
    "levels": {"bank_rate": {"change": "0"}, "2y": UNAVAILABLE,
               "10y": UNAVAILABLE},
    "spread": UNAVAILABLE,
}


def with_treasury_value(transcript: dict, tenor: str, on: str,
                        value: str) -> dict:
    """A copy of transcript with one Treasury observation changed,
    as if the source had revised it."""
    edited = copy.deepcopy(transcript)
    names = {}
    changed = 0
    for message in edited["messages"]:
        if isinstance(message["content"], str):
            continue
        for block in message["content"]:
            if block["type"] == "tool_use":
                names[block["id"]] = block["name"]
            elif (block["type"] == "tool_result"
                  and names[block["tool_use_id"]] == "get_treasury_par_curve"):
                result = json.loads(block["content"])
                for row in result["observations"]:
                    if row["tenor"] == tenor and row["date"] == on:
                        row["value"] = value
                        changed += 1
                block["content"] = json.dumps(result)
    assert changed == 1
    return edited


class TestCheckPinned(unittest.TestCase):
    def check(self, brief=None, transcript=None, pins=S1_PINS):
        return check_pinned(
            brief or read_brief(RUN_2),
            transcript or read_transcript(RUN_2),
            pins,
        )

    def test_both_runs_match_s1_pins(self):
        for run in (RUN_1, RUN_2):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_pinned(read_brief(run), read_transcript(run),
                                 S1_PINS),
                    CheckResult("C5", True, ("Pinned values match: 21",)),
                )

    def test_agent_error(self):
        # The oracle agrees with the pin: the brief is wrong.
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 8 |"))
        self.assertEqual(self.check(brief=brief), CheckResult(
            "C5", False, ("2y change: brief 8, pinned 7",),
        ))

    def test_source_data_changed(self):
        # The transcript's data agrees with the brief, not the pin.
        transcript = with_treasury_value(
            read_transcript(RUN_2), "2y", "2026-12-18", "4.82")
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 4.81 |", "| 4.82 |"))
        self.assertEqual(self.check(brief, transcript).details, (
            "2y latest: brief 4.82, pinned 4.81 "
            "(matches the transcript's data: the source data has changed "
            "since it was pinned)",
        ))

    def test_change_compared_as_number(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 7.0 |"))
        self.assertTrue(self.check(brief=brief).passed)

    def test_level_compared_as_exact_string(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 4.81 |", "| 4.810 |"))
        self.assertEqual(self.check(brief=brief).details, (
            "2y latest: brief 4.810, pinned 4.81",
        ))

    def test_blank_cell_does_not_match(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| n/a |"))
        self.assertEqual(self.check(brief=brief).details, (
            "2y change: brief none, pinned 7",
        ))

    def test_no_revision_note_when_oracle_has_no_value(self):
        # No baseline in the data, so the oracle has no change.
        transcript = run_with("2026-12-18", ("get_boe_series", boe(
            ("sonia", "2026-12-15", "3.9850"),
            ("sonia", "2026-12-16", "3.9867"))))
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW
        pins = {"levels": {"sonia": {"change": "0.12"}}}
        self.assertEqual(
            check_pinned(brief, transcript, pins).details,
            ("sonia change: brief 0.11, pinned 0.12",),
        )

    def test_only_pinned_fields_compared(self):
        brief = run_2_with(RUN_2_2Y_ROW, RUN_2_2Y_ROW.replace(
            "| 7 |", "| 8 |"))
        pins = {"levels": {"bank_rate": {"change": "0"}}}
        self.assertEqual(self.check(brief=brief, pins=pins), CheckResult(
            "C5", True, ("Pinned values match: 1",),
        ))

    def test_pinned_row_missing(self):
        brief = run_2_with(RUN_2_SONIA_ROW, "")
        self.assertEqual(self.check(brief=brief).details, (
            "sonia: missing from Table 1",
        ))

    def test_unavailable_and_absent_passes(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW
        self.assertEqual(
            check_pinned(brief, BANK_RATE_ONLY, US_UNAVAILABLE_PINS),
            CheckResult("C5", True, ("Pinned values match: 4",)),
        )

    def test_unavailable_with_figures_fails(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW + (
            "| US Treasury 10y | Unavailable | n/a | 10 | n/a |\n"
            "\n| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 (latest) | 17 |\n"
        )
        self.assertEqual(
            check_pinned(brief, BANK_RATE_ONLY, US_UNAVAILABLE_PINS).details,
            ("10y: pinned unavailable, but the brief shows 10",
             "2s10s: pinned unavailable, but the brief shows 17"),
        )

    def test_spread_pinned_but_missing(self):
        brief = run_2_with("| Date | Spread |", "| Day | Spread |")
        self.assertEqual(self.check(brief=brief).details, (
            "2s10s: Table 2 missing",
        ))

    def test_spread_mismatch(self):
        brief = run_2_with("| Weekly change | 3 |", "| Weekly change | 2 |")
        self.assertEqual(self.check(brief=brief).details, (
            "2s10s change: brief 2, pinned 3",
        ))

    def test_format_error_fails(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW * 2)
        result = self.check(brief=brief)
        self.assertFalse(result.passed)
        self.assertRegex(result.details[0], "^Table format: .*twice")


class TestCheckAttribution(unittest.TestCase):
    def test_run_1_has_none(self):
        # Run 1 predates main appending the note (1e4f9c5).
        self.assertEqual(
            check_attribution(read_brief(RUN_1), read_transcript(RUN_1)),
            CheckResult("C6", False, (
                "SONIA attribution appears 0 times; expected once",
            )),
        )

    def test_runs_2_and_3_pass(self):
        for run in (RUN_2, RUN_3):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_attribution(read_brief(run), read_transcript(run)),
                    CheckResult("C6", True, (
                        "SONIA attribution present once",
                    )),
                )

    def test_twice_fails(self):
        brief = read_brief(RUN_2) + "\n" + SONIA_NOTE + "\n"
        self.assertEqual(
            check_attribution(brief, read_transcript(RUN_2)).details,
            ("SONIA attribution appears 2 times; expected once",),
        )

    def test_not_required_without_the_note_in_results(self):
        self.assertEqual(
            check_attribution("No attribution here.", BANK_RATE_ONLY),
            CheckResult("C6", True, ("No attribution required",)),
        )

    def test_required_by_a_note_in_a_successful_result(self):
        transcript = run_with("2026-12-18", ("get_boe_series", {
            "ok": True, "observations": [], "notes": [SONIA_NOTE]}))
        self.assertFalse(check_attribution("Nothing.", transcript).passed)


BOE_URL = ("https://www.bankofengland.co.uk/boeapps/database/"
           "_iadb-fromshowcolumns.asp?CodeVer=new&xml.x=yes"
           "&Datefrom=04/Dec/2026&Dateto=18/Dec/2026"
           "&SeriesCodes=IUDBEDR,IUDSOIA")
TREASURY_URL = ("https://home.treasury.gov/resource-center/"
                "data-chart-center/interest-rates/pages/xml"
                "?data=daily_treasury_yield_curve"
                "&field_tdr_date_value_month=202612")
RUN_2_TIME = "2026-12-20T17:38:13+00:00"


def sourced(*name_results):
    return run_with("2026-12-18", *name_results)


class TestCheckSources(unittest.TestCase):
    def test_recorded_runs_pass(self):
        for run in (RUN_1, RUN_2, RUN_3):
            with self.subTest(run=run.name):
                self.assertEqual(
                    check_sources(read_brief(run), read_transcript(run)),
                    CheckResult("C7", True, (
                        "Sources give 2 URLs and their retrieval times",
                    )),
                )

    def test_url_missing(self):
        brief = read_brief(RUN_2).replace(TREASURY_URL, "(link)")
        self.assertEqual(
            check_sources(brief, read_transcript(RUN_2)),
            CheckResult("C7", False, (
                f"Sources missing URL: {TREASURY_URL}",
            )),
        )

    def test_url_only_in_the_body_does_not_count(self):
        brief = read_brief(RUN_2).replace(TREASURY_URL, "(link)")
        brief = brief.replace("**Commentary:**",
                              f"See {TREASURY_URL}.\n\n**Commentary:**")
        self.assertFalse(
            check_sources(brief, read_transcript(RUN_2)).passed)

    def test_retrieval_time_missing(self):
        brief = read_brief(RUN_2).replace(RUN_2_TIME, "today")
        self.assertEqual(
            check_sources(brief, read_transcript(RUN_2)).details,
            (f"Sources missing retrieval time: {RUN_2_TIME}",),
        )

    def test_no_sources_section(self):
        brief = brief_body(read_brief(RUN_2))
        self.assertEqual(
            len(check_sources(brief, read_transcript(RUN_2)).details), 3)

    def test_failed_fetch_not_required(self):
        transcript = sourced(
            ("get_boe_series", {"ok": True, "source_url": BOE_URL,
                                "retrieved_at": "T1", "observations": []}),
            ("get_treasury_par_curve", {"ok": False,
                                        "error_type": "fetch_failed",
                                        "message": "x"}),
        )
        brief = f"Body.\n\n**Sources**\n- {BOE_URL} retrieved T1\n"
        self.assertEqual(check_sources(brief, transcript), CheckResult(
            "C7", True, ("Sources give 1 URL and its retrieval time",)))

    def test_every_treasury_month_required(self):
        nov = TREASURY_URL.replace("202612", "202611")
        transcript = sourced(("get_treasury_par_curve", {
            "ok": True, "source_urls": [nov, TREASURY_URL],
            "retrieved_at": "T1", "observations": []}))
        # Cites the first month only: the second is still required.
        brief = f"Body.\n\n**Sources**\n- {nov} at T1\n"
        self.assertEqual(check_sources(brief, transcript).details,
                         (f"Sources missing URL: {TREASURY_URL}",))

    def test_nothing_fetched(self):
        self.assertEqual(
            check_sources("Body.", sourced()),
            CheckResult("C7", True, ("No sources fetched",)),
        )


RUN_1_COMMENTARY = (
    "UK policy rate was unchanged, and SONIA was essentially flat. "
    "US Treasury yields rose at both the 2y and 10y. The 10y rose more "
    "than the 2y, so the 2s10s curve steepened modestly."
)
RUN_3_COMMENTARY = (
    "UK policy settings were unchanged over the week. SONIA stayed in "
    "line with Bank Rate. US Treasury yields rose at both tenors. The "
    "10y rose more than the 2y, so the 2s10s curve steepened. The tool "
    "returned no notes that affect these figures."
)


def with_commentary(text: str) -> str:
    """Run 2's brief with its commentary replaced."""
    old = extract_commentary(read_brief(RUN_2))
    return run_2_with(old, text)


class TestExtractCommentary(unittest.TestCase):
    def test_inline_after_the_heading(self):
        self.assertEqual(extract_commentary(read_brief(RUN_1)),
                         RUN_1_COMMENTARY)

    def test_heading_on_its_own_line(self):
        self.assertEqual(extract_commentary(read_brief(RUN_3)),
                         RUN_3_COMMENTARY)

    def test_markdown_heading_and_stop_at_next_heading(self):
        brief = ("## Commentary\nFirst.\n\nSecond.\n\n"
                 "**Data notes:** lag.\n")
        self.assertEqual(extract_commentary(brief), "First.\n\nSecond.")

    def test_never_reads_past_the_body(self):
        # A plain "Sources:" line is not a bold heading: only the
        # body cut stops the commentary there.
        brief = "**Commentary:** Flat.\nSources:\n- url\n"
        self.assertEqual(extract_commentary(brief), "Flat.")

    def test_word_commentary_mid_line_is_not_the_heading(self):
        brief = ("The tables come before the Commentary.\n\n"
                 "**Commentary:** Flat.\n")
        self.assertEqual(extract_commentary(brief), "Flat.")

    def test_none(self):
        self.assertIsNone(extract_commentary(read_brief(RUN_2).replace(
            "**Commentary:**", "**Summary:**")))

    def test_empty_commentary_is_none(self):
        self.assertIsNone(extract_commentary("**Commentary:**\n\n**Sources**\n"))


class TestCheckCommentary(unittest.TestCase):
    def test_runs_1_and_3_pass(self):
        for run, words in ((RUN_1, 33), (RUN_3, 43)):
            with self.subTest(run=run.name):
                self.assertEqual(check_commentary(read_brief(run)),
                                 CheckResult("C8", True, (
                                     f"Commentary within the rules "
                                     f"({words} words)",)))

    def test_run_2_overclaims(self):
        self.assertEqual(check_commentary(read_brief(RUN_2)),
                         CheckResult("C8", False, (
                             'Commentary overclaims: "across the curve"',)))

    def test_phrases_ignore_case(self):
        result = check_commentary(with_commentary("Rates fell at the Long End."))
        self.assertEqual(result.details,
                         ('Commentary overclaims: "long end"',))

    def test_too_long(self):
        result = check_commentary(with_commentary("Flat. " * 81))
        self.assertEqual(result.details,
                         ("Commentary has 81 words; at most 80",))

    def test_eighty_words_pass(self):
        self.assertTrue(check_commentary(with_commentary("Flat. " * 80)).passed)

    def test_figures_not_in_the_tables(self):
        result = check_commentary(with_commentary(
            "The 2y rose 8 bp to 4.82 on 2026-12-18."))
        self.assertEqual(result.details, (
            "Commentary adds figures not in the tables: 8, 4.82",))

    def test_figures_from_the_tables_allowed(self):
        # The prompt bans new figures; restating a table's own
        # figures adds none. Compared as numbers: 7.0 is 7.
        self.assertTrue(check_commentary(with_commentary(
            "The 2y rose 7.0 bp to 4.81; 2s10s widened by 3.")).passed)

    def test_tenor_not_in_table(self):
        result = check_commentary(with_commentary(
            "The 30y and the 5-year were not shown; the 10y rose."))
        self.assertEqual(result.details,
                         ("Commentary names tenors not in Table 1: 30y, 5y",))

    def test_tenor_with_an_unavailable_row_allowed(self):
        brief = TABLE_1_HEADER + BANK_RATE_ROW + (
            "| US Treasury 10y | Unavailable | n/a | n/a | n/a |\n\n"
            "**Commentary:** The 10y was unavailable this week.\n"
        )
        self.assertTrue(check_commentary(brief).passed)

    def test_no_commentary(self):
        brief = read_brief(RUN_2).replace("**Commentary:**", "**Summary:**")
        self.assertEqual(check_commentary(brief),
                         CheckResult("C8", False, ("No commentary found",)))

    def test_every_problem_listed_in_order(self):
        text = "The 30y rose 5 bp across the curve. " + "Flat. " * 75
        self.assertEqual(check_commentary(with_commentary(text)).details, (
            "Commentary has 83 words; at most 80",
            "Commentary adds figures not in the tables: 5",
            "Commentary names tenors not in Table 1: 30y",
            'Commentary overclaims: "across the curve"',
        ))

    def test_format_error_fails(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW * 2)
        result = check_commentary(brief)
        self.assertFalse(result.passed)
        self.assertRegex(result.details[0], "^Table format: .*twice")


def run_tuple(run: Path, brief=None, transcript=None):
    return (run.name.split("_")[1],
            brief if brief is not None else read_brief(run),
            transcript if transcript is not None else read_transcript(run))


RUN_1_ID = "20261220T172506Z"
RUN_2_ID = "20261220T173811Z"
RUN_3_ID = "20261225T002134Z"


class TestCheckConsistency(unittest.TestCase):
    def test_fewer_than_two_runs(self):
        self.assertIsNone(check_consistency([]))
        self.assertIsNone(check_consistency([run_tuple(RUN_1)]))

    def test_runs_1_and_2_agree(self):
        self.assertEqual(
            check_consistency([run_tuple(RUN_1), run_tuple(RUN_2)]),
            CheckResult("C11", True, (
                "2 runs: same data-tool calls and table figures",)),
        )

    def test_run_3_differs_from_run_1_in_uk_values(self):
        self.assertEqual(
            check_consistency([run_tuple(RUN_1), run_tuple(RUN_3)]),
            CheckResult("C11", False, (
                f"{RUN_3_ID} vs {RUN_1_ID}: table figures differ: "
                "bank_rate date, bank_rate baseline_date, sonia latest, "
                "sonia date, sonia change, sonia baseline_date",)),
        )

    def test_every_later_run_compared_with_the_first(self):
        result = check_consistency(
            [run_tuple(RUN_1), run_tuple(RUN_2), run_tuple(RUN_3)])
        self.assertEqual(len(result.details), 1)
        self.assertTrue(result.details[0].startswith(
            f"{RUN_3_ID} vs {RUN_1_ID}:"))

    def test_data_tool_calls_differ(self):
        transcript = edit_call(
            read_transcript(RUN_2),
            {"start_date": "2026-12-04", "end_date": "2026-12-18",
             "tenors": ["2y", "10y"]},
            input={"start_date": "2026-12-04", "end_date": "2026-12-18"},
        )
        self.assertEqual(
            check_consistency([run_tuple(RUN_1),
                               run_tuple(RUN_2, transcript=transcript)]).details,
            (f"{RUN_2_ID} vs {RUN_1_ID}: data-tool calls differ",),
        )

    def test_call_order_does_not_matter(self):
        transcript = copy.deepcopy(read_transcript(RUN_2))
        first_turn = transcript["messages"][1]["content"]
        first_turn.reverse()
        self.assertTrue(check_consistency(
            [run_tuple(RUN_1), run_tuple(RUN_2, transcript=transcript)]).passed)

    def test_calculator_calls_not_compared(self):
        # How Claude orders its arithmetic is not consistency of
        # the brief; the figures that come out of it are.
        transcript = with_extra_call(
            read_transcript(RUN_2), "difference_bp", {"a": "5", "b": "4"},
            {"ok": True, "a": "5", "b": "4", "difference_bp": "100"})
        self.assertTrue(check_consistency(
            [run_tuple(RUN_1), run_tuple(RUN_2, transcript=transcript)]).passed)

    def test_spread_differs(self):
        brief = run_2_with("| Weekly change | 3 |", "| Weekly change | 2 |")
        self.assertEqual(
            check_consistency([run_tuple(RUN_1),
                               run_tuple(RUN_2, brief=brief)]).details,
            (f"{RUN_2_ID} vs {RUN_1_ID}: table figures differ: 2s10s change",),
        )

    def test_row_or_table_missing(self):
        brief = run_2_with(RUN_2_SONIA_ROW, "")
        brief = brief.replace("| Date | Spread |", "| Day | Spread |")
        self.assertEqual(
            check_consistency([run_tuple(RUN_1),
                               run_tuple(RUN_2, brief=brief)]).details,
            (f"{RUN_2_ID} vs {RUN_1_ID}: table figures differ: "
             "sonia row, 2s10s table",),
        )

    def test_unreadable_table(self):
        brief = run_2_with(RUN_2_SONIA_ROW, RUN_2_SONIA_ROW * 2)
        self.assertEqual(
            check_consistency([run_tuple(RUN_1),
                               run_tuple(RUN_2, brief=brief)]).details,
            (f"{RUN_2_ID} vs {RUN_1_ID}: table unreadable",),
        )

    def test_both_kinds_of_difference(self):
        transcript = edit_call(
            read_transcript(RUN_2),
            {"start_date": "2026-12-04", "end_date": "2026-12-18",
             "tenors": ["2y", "10y"]},
            input={"start_date": "2026-12-04", "end_date": "2026-12-18"},
        )
        brief = run_2_with("| Weekly change | 3 |", "| Weekly change | 2 |")
        self.assertEqual(
            check_consistency([run_tuple(RUN_1),
                               run_tuple(RUN_2, brief, transcript)]).details,
            (f"{RUN_2_ID} vs {RUN_1_ID}: data-tool calls differ",
             f"{RUN_2_ID} vs {RUN_1_ID}: table figures differ: 2s10s change"),
        )


class TestGraderFixes(unittest.TestCase):
    """Fixes after the first full batch (26 Dec): F1 to F5, G2."""

    # F1: Table 2 rows named in any of the forms the prompt allows.
    def test_f1_plain_dated_rows_in_order(self):
        self.assertEqual(parse_tables(read_brief(RUN_4))["spread"], {
            "latest": "17", "latest_date": "2026-12-18",
            "baseline": "14", "baseline_date": "2026-12-11",
            "change": "3"})

    def test_f1_latest_and_baseline_words_anywhere(self):
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW + (
            "\n| Date | Spread |\n|---|---|\n"
            "| Latest (2026-12-18) | 17 |\n"
            "| BASELINE date: 2026-12-11 | 14 |\n"
            "| Weekly change | 3 |\n")
        self.assertEqual(parse_tables(brief)["spread"], {
            "latest": "17", "latest_date": "2026-12-18",
            "baseline": "14", "baseline_date": "2026-12-11",
            "change": "3"})

    def test_f1_words_without_dates(self):
        # S5's form when Treasury had no data.
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW + (
            "\n| Date | Spread |\n|---|---|\n"
            "| Latest date | Unavailable |\n"
            "| Baseline date | Unavailable |\n"
            "| Weekly change | Unavailable |\n")
        self.assertEqual(parse_tables(brief)["spread"],
                         dict.fromkeys(["latest", "latest_date", "baseline",
                                        "baseline_date", "change"]))

    def test_f1_word_beats_order(self):
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW + (
            "\n| Date | Spread |\n|---|---|\n"
            "| Baseline 2026-12-11 | 14 |\n"
            "| Latest 2026-12-18 | 17 |\n")
        spread = parse_tables(brief)["spread"]
        self.assertEqual((spread["latest"], spread["baseline"]), ("17", "14"))

    def test_f1_rows_without_dates(self):
        spread = parse_tables(read_brief(RUN_5))["spread"]
        self.assertEqual(spread, {
            "latest": None, "latest_date": "2026-12-18",
            "baseline": None, "baseline_date": "2026-12-11",
            "change": None})

    def test_f1_third_dated_row_is_an_error(self):
        brief = TABLE_1_HEADER + RUN_2_SONIA_ROW + (
            "\n| Date | Spread |\n|---|---|\n"
            "| 2026-12-18 | 17 |\n| 2026-12-11 | 14 |\n"
            "| 2026-12-04 | 12 |\n")
        with self.assertRaisesRegex(TableFormatError, "twice"):
            parse_tables(brief)

    def test_f1_run_4_passes_c2(self):
        self.assertTrue(check_table_values(
            read_brief(RUN_4), read_transcript(RUN_4)).passed)

    # F2: dates written in words are not figures.
    def test_f2_dates_in_words(self):
        self.assertEqual(brief_figures(
            "rose on 16\u201317 December, held on 18 Dec, fell on "
            "December 17, eased by the 17th and 18th, in December 2026"),
            [])

    def test_f2_run_6_figures(self):
        self.assertNotIn("17", brief_figures(brief_body(read_brief(RUN_6))))

    def test_f2_no_month_name_no_removal(self):
        self.assertEqual(brief_figures("may 5 rows"), ["5"])

    # F3: "N days" is a duration, not a figure.
    def test_f3_durations(self):
        self.assertEqual(brief_figures(
            "on or before 7 days earlier; a lag of 1 to 2 business days"),
            [])

    # F4: numbers quoted from a failed tool's error message.
    def test_f4_error_message_numbers_traced(self):
        self.assertTrue(check_figures_traced(
            read_brief(RUN_5), read_transcript(RUN_5)).passed)

    def test_f4_only_failed_results_messages(self):
        transcript = run_with("2026-12-18", ("get_boe_series", {
            "ok": True, "observations": [], "message": "HTTP 503"}))
        self.assertEqual(
            check_figures_traced("Got 503.", transcript).details,
            ("Not in any tool result: 503",))

    def test_f2_f3_run_6_c1_passes(self):
        self.assertTrue(check_figures_traced(
            read_brief(RUN_6), read_transcript(RUN_6)).passed)

    # G2: a row with no data must not show dates either.
    def test_g2_spread_dates_without_data(self):
        self.assertIn(
            "2s10s: no data in tool results, but the brief shows "
            "2026-12-18, 2026-12-11",
            check_table_values(read_brief(RUN_5),
                               read_transcript(RUN_5)).details)

    def test_g2_level_baseline_date_without_data(self):
        self.assertIn(
            "10y: no data in tool results, but the brief shows 2026-12-11",
            check_table_values(read_brief(RUN_6),
                               read_transcript(RUN_6)).details)
