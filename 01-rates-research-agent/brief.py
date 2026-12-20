"""Weekly rates brief: Claude calls the data tools and drafts it."""

import argparse
import inspect
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
from dotenv import load_dotenv

from boe_tool import SONIA_NOTE, get_boe_series
from calc_tool import difference_bp, subtract_bp
from treasury_tool import get_treasury_par_curve

MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 4096
MAX_TURNS = 10
LOOKBACK_DAYS = 14
FRIDAY = 4  # date.weekday(): Monday is 0
LONDON = ZoneInfo("Europe/London")
HERE = Path(__file__).resolve().parent
BRIEFS_DIR = HERE / "briefs"
ENV_PATH = HERE.parent / ".env"
# Licence texts that must appear in the brief whenever a tool returns
# them; appended by main, not left to the model.
ATTRIBUTION_NOTES = (SONIA_NOTE,)

TOOL_FUNCTIONS = {
    "get_boe_series": get_boe_series,
    "get_treasury_par_curve": get_treasury_par_curve,
    "difference_bp": difference_bp,
    "subtract_bp": subtract_bp,
}

_DATE = {"type": "string", "description": "YYYY-MM-DD"}
_END_DATE = {
    "type": "string",
    "description": "YYYY-MM-DD, at most 366 days after start_date",
}
_ON_ERROR = (
    "Read 'notes' every time. On ok false, read error_type and "
    "message: fix invalid_input and retry; retry fetch_failed at "
    "most once."
)

TOOLS = [
    {
        "name": "get_boe_series",
        "description": (
            "Daily Bank of England data in percent: Bank Rate "
            "(official policy rate) and SONIA (overnight index "
            "average). One row per series per business day. "
            "Publication lags: Bank Rate is about one working day "
            "behind, SONIA about two, so the latest row can be "
            "earlier than end_date and the two series can end on "
            "different dates; latest_available gives the last "
            "published date per series. Quote the 'value' field "
            "(padded to 4 decimals); 'value_raw' is as sent. A "
            "range with no business days returns ok true, no "
            "observations, and a note. " + _ON_ERROR
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "series": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["bank_rate", "sonia"],
                    },
                    "minItems": 1,
                    "uniqueItems": True,
                },
                "start_date": _DATE,
                "end_date": _END_DATE,
            },
            "required": ["series", "start_date", "end_date"],
        },
    },
    {
        "name": "get_treasury_par_curve",
        "description": (
            "US Treasury daily par yield curve rates in percent, one "
            "row per tenor per US business day, values exactly as "
            "Treasury publishes them (2 decimals). Tenor names: 1m, "
            "1.5m, 2m, 3m, 4m, 6m, 1y, 2y, 3y, 5y, 7y, 10y, 20y, "
            "30y. Request only the tenors you need; omit tenors for "
            "all. Published after the US close, so the latest row "
            "can be earlier than end_date. Months after the current "
            "New York month are not requested and a note says so. "
            + _ON_ERROR
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": _DATE,
                "end_date": _END_DATE,
                "tenors": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "pattern": r"^\d+(\.\d+)?[my]$",
                    },
                    "minItems": 1,
                    "uniqueItems": True,
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "difference_bp",
        "description": (
            "Exact difference a minus b in basis points, for two "
            "values in percent. Use it for every spread and change "
            "of a rate; never work out a figure yourself. Pass the "
            "'value' strings exactly as a data tool returned them. "
            "Spread: a is the longer tenor, b the shorter, same date "
            "(2s10s: a=10y, b=2y). Change: a is the later value, b "
            "the earlier. For inputs already in bp, use subtract_bp."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "a": {"type": "string", "description": "e.g. '4.91'"},
                "b": {"type": "string", "description": "e.g. '4.70'"},
            },
            "required": ["a", "b"],
        },
    },
    {
        "name": "subtract_bp",
        "description": (
            "Exact difference a minus b, where both are already in "
            "basis points; the result is in basis points, not "
            "scaled. Use it only for the change in a spread: pass "
            "two difference_bp results exactly as returned (2s10s "
            "change: a is the later spread, b the earlier). Never "
            "pass percentages; use difference_bp for those."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "a": {"type": "string", "description": "e.g. '21'"},
                "b": {"type": "string", "description": "e.g. '18'"},
            },
            "required": ["a", "b"],
        },
    },
]


def _bad_call(message: str) -> tuple[dict, bool]:
    error = {"ok": False, "error_type": "invalid_input", "message": message}
    return error, True


def dispatch(
    name: str, tool_input: dict, functions: dict = TOOL_FUNCTIONS
) -> tuple[dict, bool]:
    """Run one tool call from Claude; return (result, is_error).

    A bad call (unknown tool, unknown or missing argument) is
    returned as invalid_input without running the tool. Exceptions
    raised by the tool itself propagate: they are bugs.
    """
    func = functions.get(name)
    if func is None:
        return _bad_call(
            f"Unknown tool {name!r}; available: "
            f"{', '.join(sorted(functions))}."
        )
    params = inspect.signature(func).parameters
    unknown = sorted(set(tool_input) - set(params))
    if unknown:
        return _bad_call(
            f"Unknown argument(s) for {name}: {', '.join(unknown)}."
        )
    missing = [
        p for p, spec in params.items()
        if spec.default is inspect.Parameter.empty
        and p not in tool_input
    ]
    if missing:
        return _bad_call(
            f"Missing argument(s) for {name}: {', '.join(missing)}."
        )
    result = func(**tool_input)
    return result, result.get("ok") is False


class AgentError(Exception):
    """The run ended without a final answer (turn cap or stop reason)."""


def _tool_results(content: list, functions: dict) -> list[dict]:
    """One tool_result per tool_use block, in the same order."""
    results = []
    for block in content:
        if block.type != "tool_use":
            continue
        result, is_error = dispatch(block.name, block.input, functions)
        results.append({
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": json.dumps(result),
            "is_error": is_error,
        })
    return results


def run_agent(
    client,
    system: str,
    user_message: str,
    messages: list,
    max_turns: int = MAX_TURNS,
    functions: dict = TOOL_FUNCTIONS,
) -> str:
    """Run the tool loop until Claude ends its turn; return its text.

    messages is the caller's list and is appended to in place, so
    the caller still holds the history if this raises. Raises
    AgentError after max_turns API calls without a final answer, or
    on any stop reason other than end_turn and tool_use. Exceptions
    from a tool propagate.
    """
    messages.append({"role": "user", "content": user_message})
    for _ in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=TOOLS,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "end_turn":
            return "\n\n".join(
                b.text for b in response.content if b.type == "text"
            )
        if response.stop_reason != "tool_use":
            raise AgentError(
                f"Claude stopped with stop_reason "
                f"{response.stop_reason!r}, not end_turn."
            )
        messages.append({
            "role": "user",
            "content": _tool_results(response.content, functions),
        })
    raise AgentError(f"No final answer after {max_turns} turns.")


def week_window(today: date, week_ending: date | None = None) -> dict:
    """The week the brief covers and the first date to fetch from.

    Default week_ending: the latest Friday strictly before today, so
    a run on a Friday covers the previous, fully published week.
    start_date is LOOKBACK_DAYS earlier, enough for each series'
    7-day baseline despite publication lags and holidays.
    """
    if week_ending is None:
        days_back = (today.weekday() - FRIDAY) % 7 or 7
        week_ending = today - timedelta(days=days_back)
    elif week_ending > today:
        raise ValueError(
            f"week_ending {week_ending.isoformat()} is after today "
            f"({today.isoformat()})."
        )
    start = week_ending - timedelta(days=LOOKBACK_DAYS)
    return {
        "week_ending": week_ending.isoformat(),
        "start_date": start.isoformat(),
    }


SYSTEM_PROMPT = """\
You write a weekly rates brief for bank treasury and ALM readers.

Figures
- Use only figures from tool results in this conversation. Never
  state a rate, date, spread or change from memory.
- Quote levels from the 'value' field exactly as returned.
- Every spread and change must come from difference_bp (percent
  inputs) or subtract_bp (bp inputs). Quote the result exactly; do
  not round, convert or compute anything yourself.
- Request the whole date range given in the user message in one
  call per source where you can.

Weekly change, for each series separately
- Latest: the last observation on or before the week-ending date.
- Baseline: the last observation on or before 7 days before the
  latest observation's date.
- Always give both dates. If the data has no baseline, say so; do
  not substitute another date.

Contents, in this order
1. Bank Rate, SONIA, US Treasury 2y and 10y par yields: latest
   level and date, weekly change in bp, baseline date.
2. 2s10s (10y minus 2y, same date): at the latest date and at the
   baseline date via difference_bp; weekly change via subtract_bp.

Gaps
- If a figure cannot be obtained, say it is unavailable and why.
  Never estimate.
- Mention any tool note that affects a figure, such as a latest
  date earlier than the week-ending date.

Format
- Markdown. Title: "Weekly rates brief: week ending YYYY-MM-DD".
- Table 1: Series | Latest | Date | Weekly change (bp) | Baseline
  date, for Bank Rate, SONIA, US Treasury 2y and 10y.
- Table 2, US 2s10s (bp): Date | Spread, with rows for the latest
  date and the baseline date, then a Weekly change row.
- Then at most 80 words of commentary. It may describe direction
  (rose, steepened) but must add no new figures.
- End with Sources: each source name, URL(s) and retrieved_at.
"""


def user_message(window: dict) -> str:
    """The run's request: the week and the date range to fetch."""
    return (
        f"Week ending {window['week_ending']}. Use data from "
        f"{window['start_date']} to {window['week_ending']}."
    )


def attribution_notes(messages: list) -> list[str]:
    """Licence notes found in the run's tool results, each once."""
    found = []
    for message in messages:
        if message["role"] != "user" or isinstance(message["content"], str):
            continue
        for block in message["content"]:
            if block["type"] != "tool_result":
                continue
            for note in json.loads(block["content"]).get("notes", []):
                if note in ATTRIBUTION_NOTES and note not in found:
                    found.append(note)
    return found


def _with_attribution(brief: str, messages: list) -> str:
    """The brief plus any licence note Claude did not quote itself."""
    missing = [n for n in attribution_notes(messages) if n not in brief]
    if not missing:
        return brief
    lines = "\n".join(f"- {note}" for note in missing)
    return f"{brief}\n\n**Attribution:**\n{lines}\n"


def _jsonable(obj):
    """json.dumps fallback: SDK content blocks to plain dicts."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    raise TypeError(f"Cannot save {type(obj).__name__} in a transcript.")


def main(argv=None, client=None, now=None, out_dir=BRIEFS_DIR) -> int:
    """Write this week's brief and its transcript; return the exit code.

    client, now and out_dir are for tests. now must be timezone-aware;
    it gives both the run id (UTC) and today's date (London).
    """
    parser = argparse.ArgumentParser(description="Weekly rates brief.")
    parser.add_argument(
        "--week-ending",
        type=date.fromisoformat,
        help="YYYY-MM-DD; default: the latest Friday before today",
    )
    args = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(LONDON).date()
    try:
        window = week_window(today, args.week_ending)
    except ValueError as exc:
        parser.error(str(exc))
    if client is None:
        load_dotenv(ENV_PATH)
        client = anthropic.Anthropic()

    run_id = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = f"{window['week_ending']}_{run_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    messages = []
    try:
        brief = run_agent(client, SYSTEM_PROMPT, user_message(window), messages)
    except AgentError as exc:
        print(f"No brief written: {exc}", file=sys.stderr)
        return 1
    finally:
        transcript = {
            "run_id": run_id,
            "model": MODEL,
            "window": window,
            "system": SYSTEM_PROMPT,
            "messages": messages,
        }
        (out_dir / f"{stem}.transcript.json").write_text(
            json.dumps(transcript, default=_jsonable, indent=2)
        )
    brief_path = out_dir / f"{stem}.md"
    brief_path.write_text(_with_attribution(brief, messages))
    print(f"Brief: {brief_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
