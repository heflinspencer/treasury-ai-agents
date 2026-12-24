import json
import unittest
from pathlib import Path

from eval_checks import (
    CheckResult,
    brief_body,
    brief_figures,
    check_figures_traced,
    result_numbers,
)

RUNS = Path(__file__).parent / "fixtures" / "runs"
RUN_1 = RUNS / "2026-12-18_20261220T172506Z"
RUN_2 = RUNS / "2026-12-18_20261220T173811Z"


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


def tool_use(name: str, tool_input: dict) -> dict:
    return {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t0", "name": name,
         "input": tool_input},
    ]}


# Both live runs for the week ending 18 Dec give the same
# figures in the same order: table 1 (level, change per
# series), table 2 (2s10s latest, baseline, change), then
# the "7" in the Data notes ("on or before 7 days before").
WEEK_18_DEC = [
    "4.0000", "0", "3.9867", "0.11",
    "4.81", "7", "4.98", "10",
    "17", "14", "3",
    "7",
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
            "C1", True, ("12 figures, all in tool results",),
        ))

    def test_run_2_passes(self):
        result = check_figures_traced(
            read_brief(RUN_2), read_transcript(RUN_2)
        )
        self.assertTrue(result.passed)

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
