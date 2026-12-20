import copy
import inspect
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from anthropic.types import TextBlock, ToolUseBlock

import brief
from brief import (
    MAX_TOKENS, MODEL, SYSTEM_PROMPT, TOOL_FUNCTIONS, TOOLS, AgentError,
    attribution_notes, dispatch, main, run_agent, user_message,
    week_window,
)
from boe_tool import SERIES_CODES, SONIA_NOTE, get_boe_series
from calc_tool import difference_bp, subtract_bp
from treasury_tool import get_treasury_par_curve


def fake_tool(start_date, end_date, tenors=None):
    fake_tool.calls.append((start_date, end_date, tenors))
    return {"ok": True, "observations": []}


def failing_tool(start_date):
    return {"ok": False, "error_type": "fetch_failed", "message": "Down."}


def buggy_tool(start_date):
    raise RuntimeError("bug")


FAKES = {
    "fake_tool": fake_tool,
    "failing_tool": failing_tool,
    "buggy_tool": buggy_tool,
}


class TestDispatch(unittest.TestCase):
    def setUp(self):
        fake_tool.calls = []

    def test_valid_call_runs_tool(self):
        result, is_error = dispatch(
            "fake_tool",
            {"start_date": "2026-12-14", "end_date": "2026-12-18"},
            FAKES,
        )
        self.assertEqual(result, {"ok": True, "observations": []})
        self.assertIs(is_error, False)
        self.assertEqual(
            fake_tool.calls, [("2026-12-14", "2026-12-18", None)]
        )

    def test_ok_false_is_error(self):
        result, is_error = dispatch(
            "failing_tool", {"start_date": "2026-12-14"}, FAKES
        )
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "fetch_failed")

    def test_unknown_tool(self):
        result, is_error = dispatch("get_libor", {}, FAKES)
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("get_libor", result["message"])
        self.assertIn("buggy_tool, failing_tool, fake_tool",
                      result["message"])

    def test_unknown_argument_not_called(self):
        result, is_error = dispatch(
            "fake_tool",
            {"start_date": "2026-12-14", "end_date": "2026-12-18",
             "series": ["sonia"], "_now": "x"},
            FAKES,
        )
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("_now, series", result["message"])
        self.assertEqual(fake_tool.calls, [])

    def test_missing_argument_not_called(self):
        result, is_error = dispatch(
            "fake_tool", {"start_date": "2026-12-14"}, FAKES
        )
        self.assertIs(is_error, True)
        self.assertIn("end_date", result["message"])
        self.assertNotIn("tenors", result["message"])
        self.assertEqual(fake_tool.calls, [])

    def test_tool_exception_propagates(self):
        with self.assertRaises(RuntimeError):
            dispatch("buggy_tool", {"start_date": "2026-12-14"}, FAKES)

    def test_registry_contents(self):
        self.assertEqual(TOOL_FUNCTIONS, {
            "get_boe_series": get_boe_series,
            "get_treasury_par_curve": get_treasury_par_curve,
            "difference_bp": difference_bp,
            "subtract_bp": subtract_bp,
        })


class TestToolSchemas(unittest.TestCase):
    def test_names_match_functions(self):
        self.assertEqual(
            [t["name"] for t in TOOLS], list(TOOL_FUNCTIONS)
        )

    def test_properties_match_signatures(self):
        for tool in TOOLS:
            with self.subTest(tool=tool["name"]):
                params = inspect.signature(
                    TOOL_FUNCTIONS[tool["name"]]
                ).parameters
                schema = tool["input_schema"]
                self.assertEqual(
                    set(schema["properties"]), set(params)
                )
                required = {
                    p for p, spec in params.items()
                    if spec.default is inspect.Parameter.empty
                }
                self.assertEqual(set(schema["required"]), required)

    def test_boe_series_enum_matches_tool(self):
        boe = next(t for t in TOOLS if t["name"] == "get_boe_series")
        enum = boe["input_schema"]["properties"]["series"]["items"]["enum"]
        self.assertEqual(set(enum), set(SERIES_CODES))

    def test_every_tool_has_a_description(self):
        for tool in TOOLS:
            with self.subTest(tool=tool["name"]):
                self.assertGreater(len(tool["description"]), 50)


def text(t):
    return TextBlock(type="text", text=t)


def tool_use(block_id, name, tool_input):
    return ToolUseBlock(
        type="tool_use", id=block_id, name=name, input=tool_input
    )


def reply(*blocks, stop="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


class FakeClient:
    """Stands in for anthropic.Anthropic: client.messages.create.

    Returns the scripted replies in order and records a deep copy
    of each call's arguments, because run_agent keeps appending to
    the same messages list after the call.
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


WEEK = {"start_date": "2026-12-14", "end_date": "2026-12-18"}


class TestRunAgentHappyPaths(unittest.TestCase):
    def setUp(self):
        fake_tool.calls = []

    def test_text_only_reply(self):
        client = FakeClient(reply(text("Brief.")))
        messages = []
        final = run_agent(client, "System.", "Go.", messages, functions=FAKES)
        self.assertEqual(final, "Brief.")
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["model"], MODEL)
        self.assertEqual(call["max_tokens"], MAX_TOKENS)
        self.assertEqual(call["system"], "System.")
        self.assertEqual(call["tools"], TOOLS)
        self.assertEqual(
            call["messages"], [{"role": "user", "content": "Go."}]
        )
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[1]["role"], "assistant")

    def test_one_tool_round(self):
        first = reply(
            text("I'll fetch the data."),
            tool_use("toolu_1", "fake_tool", WEEK),
            stop="tool_use",
        )
        client = FakeClient(first, reply(text("Brief.")))
        messages = []
        final = run_agent(client, "System.", "Go.", messages, functions=FAKES)
        self.assertEqual(final, "Brief.")
        self.assertEqual(fake_tool.calls, [("2026-12-14", "2026-12-18", None)])
        # The assistant turn is stored exactly as returned.
        self.assertIs(messages[1]["content"], first.content)
        self.assertEqual(
            messages[2],
            {
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": json.dumps(
                        {"ok": True, "observations": []}
                    ),
                    "is_error": False,
                }],
            },
        )
        # The second call saw the whole history.
        self.assertEqual(len(client.calls[1]["messages"]), 3)
        self.assertEqual(len(messages), 4)

    def test_two_tools_in_one_turn(self):
        first = reply(
            tool_use("toolu_a", "fake_tool", WEEK),
            tool_use("toolu_b", "failing_tool", {"start_date": "2026-12-14"}),
            stop="tool_use",
        )
        client = FakeClient(first, reply(text("Brief.")))
        messages = []
        run_agent(client, "System.", "Go.", messages, functions=FAKES)
        self.assertEqual(len(messages), 4)
        results = messages[2]["content"]
        self.assertEqual(
            [r["tool_use_id"] for r in results], ["toolu_a", "toolu_b"]
        )
        self.assertEqual([r["is_error"] for r in results], [False, True])

    def test_bad_input_is_error_and_continues(self):
        bad = dict(WEEK, _now="2026-12-19")
        first = reply(tool_use("toolu_1", "fake_tool", bad), stop="tool_use")
        client = FakeClient(first, reply(text("Brief.")))
        messages = []
        final = run_agent(client, "System.", "Go.", messages, functions=FAKES)
        self.assertEqual(final, "Brief.")
        self.assertEqual(fake_tool.calls, [])
        result = messages[2]["content"][0]
        self.assertTrue(result["is_error"])
        sent = json.loads(result["content"])
        self.assertEqual(sent["error_type"], "invalid_input")
        self.assertIn("_now", sent["message"])
        self.assertEqual(len(client.calls), 2)


class TestRunAgentFailurePaths(unittest.TestCase):
    def setUp(self):
        fake_tool.calls = []

    def test_turn_cap(self):
        # One reply more than the cap, so an extra call would be
        # visible in client.calls rather than as an IndexError.
        replies = [
            reply(tool_use(f"toolu_{i}", "fake_tool", WEEK), stop="tool_use")
            for i in range(4)
        ]
        client = FakeClient(*replies)
        messages = []
        with self.assertRaises(AgentError) as ctx:
            run_agent(
                client, "System.", "Go.", messages,
                max_turns=3, functions=FAKES,
            )
        self.assertEqual(len(client.calls), 3)
        self.assertIn("3 turns", str(ctx.exception))

    def test_other_stop_reasons_raise(self):
        for stop in [
            "max_tokens", "refusal", "stop_sequence", "pause_turn",
            "model_context_window_exceeded",
        ]:
            with self.subTest(stop=stop):
                client = FakeClient(reply(text("Partial."), stop=stop))
                messages = []
                with self.assertRaises(AgentError) as ctx:
                    run_agent(
                        client, "System.", "Go.", messages, functions=FAKES
                    )
                self.assertIn(stop, str(ctx.exception))
                # The cut-off reply is kept for the transcript.
                self.assertEqual(len(messages), 2)

    def test_tool_exception_propagates_with_history(self):
        first = reply(
            tool_use("toolu_1", "buggy_tool", {"start_date": "2026-12-14"}),
            stop="tool_use",
        )
        client = FakeClient(first, reply(text("Brief.")))
        messages = []
        with self.assertRaises(RuntimeError):
            run_agent(client, "System.", "Go.", messages, functions=FAKES)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"])
        self.assertIs(messages[1]["content"], first.content)

    def test_text_blocks_joined(self):
        client = FakeClient(reply(text("Part one."), text("Part two.")))
        final = run_agent(client, "System.", "Go.", [], functions=FAKES)
        self.assertEqual(final, "Part one.\n\nPart two.")


class TestWeekWindow(unittest.TestCase):
    def window(self, week_ending, start_date):
        return {"week_ending": week_ending, "start_date": start_date}

    def test_saturday_gives_previous_day(self):
        self.assertEqual(
            week_window(date(2026, 12, 19)),
            self.window("2026-12-18", "2026-12-04"),
        )

    def test_friday_gives_previous_week(self):
        self.assertEqual(
            week_window(date(2026, 12, 18)),
            self.window("2026-12-11", "2026-11-27"),
        )

    def test_monday_gives_last_friday(self):
        self.assertEqual(
            week_window(date(2026, 12, 21)),
            self.window("2026-12-18", "2026-12-04"),
        )

    def test_across_year_end(self):
        # 1 Jan 2027 is a Friday and a holiday in both countries.
        self.assertEqual(
            week_window(date(2027, 1, 2)),
            self.window("2027-01-01", "2026-12-18"),
        )

    def test_explicit_date_used(self):
        self.assertEqual(
            week_window(date(2026, 12, 19), date(2026, 12, 11)),
            self.window("2026-12-11", "2026-11-27"),
        )

    def test_explicit_today_allowed(self):
        self.assertEqual(
            week_window(date(2026, 12, 16), date(2026, 12, 16)),
            self.window("2026-12-16", "2026-12-02"),
        )

    def test_explicit_future_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            week_window(date(2026, 12, 16), date(2026, 12, 17))
        self.assertIn("2026-12-17", str(ctx.exception))
        self.assertIn("2026-12-16", str(ctx.exception))


# snake_case words in the prompt that are result fields, not tools.
PROMPT_FIELDS = {"retrieved_at"}


class TestPrompt(unittest.TestCase):
    def test_named_tools_exist(self):
        named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", SYSTEM_PROMPT))
        tools = {tool["name"] for tool in TOOLS}
        self.assertEqual(named - PROMPT_FIELDS - tools, set())

    def test_calc_tools_named(self):
        for name in ("difference_bp", "subtract_bp"):
            with self.subTest(name=name):
                self.assertIn(name, SYSTEM_PROMPT)

    def test_user_message(self):
        window = {"week_ending": "2026-12-18", "start_date": "2026-12-04"}
        self.assertEqual(
            user_message(window),
            "Week ending 2026-12-18. Use data from 2026-12-04 to "
            "2026-12-18.",
        )


# Saturday 19 Dec 2026, 17:15 UTC: the default week ends Friday 18 Dec.
NOW = datetime(2026, 12, 19, 17, 15, tzinfo=timezone.utc)
STEM = "2026-12-18_20261219T171500Z"


class MainHarness:
    """Shared setUp and helpers for tests that run main."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()

    def run_main(self, client, argv=(), now=NOW):
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return main(list(argv), client=client, now=now, out_dir=self.out)

    def transcript(self, stem=STEM):
        path = self.out / f"{stem}.transcript.json"
        return json.loads(path.read_text())


class TestMain(MainHarness, unittest.TestCase):
    def test_success_writes_brief_and_transcript(self):
        code = self.run_main(FakeClient(reply(text("Brief."))))
        self.assertEqual(code, 0)
        self.assertEqual((self.out / f"{STEM}.md").read_text(), "Brief.")
        saved = self.transcript()
        self.assertEqual(
            set(saved), {"run_id", "model", "window", "system", "messages"}
        )
        self.assertEqual(saved["run_id"], "20261219T171500Z")
        self.assertEqual(saved["model"], MODEL)
        self.assertEqual(saved["system"], SYSTEM_PROMPT)
        self.assertEqual(
            saved["window"],
            {"week_ending": "2026-12-18", "start_date": "2026-12-04"},
        )
        self.assertEqual(
            saved["messages"][0]["content"], user_message(saved["window"])
        )
        # SDK blocks were serialised, not stringified.
        self.assertEqual(
            saved["messages"][1]["content"][0],
            {"type": "text", "text": "Brief.", "citations": None},
        )
        self.assertIn(f"{STEM}.md", self.stdout.getvalue())

    def test_agent_error_keeps_transcript_no_brief(self):
        client = FakeClient(reply(text("Partial."), stop="max_tokens"))
        self.assertEqual(self.run_main(client), 1)
        self.assertFalse((self.out / f"{STEM}.md").exists())
        self.assertEqual(len(self.transcript()["messages"]), 2)
        self.assertIn("max_tokens", self.stderr.getvalue())

    def test_exception_propagates_with_transcript(self):
        # A real tool round, then the API call fails.
        first = reply(
            tool_use("toolu_1", "difference_bp", {"a": "4.91", "b": "4.70"}),
            stop="tool_use",
        )
        client = FakeClient(first, RuntimeError("connection lost"))
        with self.assertRaises(RuntimeError):
            self.run_main(client)
        messages = self.transcript()["messages"]
        self.assertEqual(len(messages), 3)
        sent = json.loads(messages[2]["content"][0]["content"])
        self.assertEqual(sent["difference_bp"], "21")
        self.assertFalse((self.out / f"{STEM}.md").exists())

    def test_future_week_ending_is_usage_error(self):
        client = FakeClient()
        with self.assertRaises(SystemExit) as ctx:
            self.run_main(client, ["--week-ending", "2026-12-25"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("after today", self.stderr.getvalue())
        self.assertEqual(client.calls, [])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_explicit_week_ending(self):
        self.run_main(
            FakeClient(reply(text("Brief."))),
            ["--week-ending", "2026-12-11"],
        )
        self.assertEqual(
            self.transcript("2026-12-11_20261219T171500Z")["window"],
            {"week_ending": "2026-12-11", "start_date": "2026-11-27"},
        )

    def test_run_id_is_utc(self):
        # 12:15 in New York is 17:15 UTC.
        now = datetime(2026, 12, 19, 12, 15, tzinfo=ZoneInfo("America/New_York"))
        self.run_main(FakeClient(reply(text("Brief."))), now=now)
        self.assertTrue((self.out / f"{STEM}.md").exists())

    def test_today_is_london_date(self):
        # 23:30 UTC on Friday 19 June is 00:30 on Saturday 20 June in
        # London (BST): the week ends 19 June. A UTC date would give
        # Friday, so the previous week (12 June).
        now = datetime(2026, 6, 19, 23, 30, tzinfo=timezone.utc)
        self.run_main(FakeClient(reply(text("Brief."))), now=now)
        saved = self.transcript("2026-06-19_20260619T233000Z")
        self.assertEqual(saved["window"]["week_ending"], "2026-06-19")


def tool_result_message(*results):
    """A user turn of tool_result blocks, as run_agent builds it."""
    return {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": f"toolu_{i}",
                "content": json.dumps(result),
                "is_error": result.get("ok") is False,
            }
            for i, result in enumerate(results)
        ],
    }


OTHER_NOTE = "No observations between 2026-12-05 and 2026-12-06."


class TestAttributionNotes(unittest.TestCase):
    def test_sonia_note_found(self):
        messages = [
            {"role": "user", "content": "Go."},
            tool_result_message({"ok": True, "notes": [SONIA_NOTE]}),
        ]
        self.assertEqual(attribution_notes(messages), [SONIA_NOTE])

    def test_other_notes_ignored(self):
        messages = [tool_result_message({"ok": True, "notes": [OTHER_NOTE]})]
        self.assertEqual(attribution_notes(messages), [])

    def test_same_note_returned_once(self):
        messages = [
            tool_result_message({"ok": True, "notes": [SONIA_NOTE]}),
            tool_result_message(
                {"ok": True, "notes": [OTHER_NOTE, SONIA_NOTE]}
            ),
        ]
        self.assertEqual(attribution_notes(messages), [SONIA_NOTE])

    def test_error_result_without_notes(self):
        error = {"ok": False, "error_type": "fetch_failed", "message": "Down."}
        messages = [tool_result_message(error)]
        self.assertEqual(attribution_notes(messages), [])


def fake_boe(series, start_date, end_date):
    notes = [SONIA_NOTE] if "sonia" in series else []
    return {"ok": True, "observations": [], "notes": notes}


BOE_CALL = {
    "series": ["sonia"], "start_date": "2026-12-04", "end_date": "2026-12-18",
}


class TestMainAttribution(MainHarness, unittest.TestCase):
    def run_with_boe(self, series, final_text):
        call = dict(BOE_CALL, series=series)
        client = FakeClient(
            reply(tool_use("toolu_1", "get_boe_series", call), stop="tool_use"),
            reply(text(final_text)),
        )
        with patch.dict(brief.TOOL_FUNCTIONS, {"get_boe_series": fake_boe}):
            self.assertEqual(self.run_main(client), 0)
        return (self.out / f"{STEM}.md").read_text()

    def test_note_appended_when_sonia_fetched(self):
        written = self.run_with_boe(["sonia"], "Brief.")
        self.assertEqual(
            written, f"Brief.\n\n**Attribution:**\n- {SONIA_NOTE}\n"
        )

    def test_no_section_without_note(self):
        written = self.run_with_boe(["bank_rate"], "Brief.")
        self.assertEqual(written, "Brief.")

    def test_not_repeated_when_already_quoted(self):
        quoted = f"Brief.\n\nSources: {SONIA_NOTE}"
        written = self.run_with_boe(["sonia"], quoted)
        self.assertEqual(written, quoted)
