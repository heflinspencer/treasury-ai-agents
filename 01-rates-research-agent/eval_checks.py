"""Evaluation checks for the weekly rates brief.

Pure functions over a saved run: the brief as delivered (.md)
and its transcript (.transcript.json). No network, no API.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from boe_tool import SONIA_NOTE

# A line that starts the Sources or Attribution section:
# "**Sources:**", "**Sources**", "## Sources", "Attribution:".
_END_OF_BODY = re.compile(
    r"^[ \t]*(?:#+[ \t]*)?\**[ \t]*(?:Sources|Attribution)\b",
    re.MULTILINE,
)

# Removed before figures are read, in this order: table
# labels ("Table 1"), dates (or "2026-12-18" would give 2026,
# -12, -18), then 2s10s (or its "10s" would survive), then
# tenor names.
_TABLE_LABEL = re.compile(r"\bTable \d+\b")
_MONTH = (r"(?:January|February|March|April|May|June|July|August|"
          r"September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|"
          r"Aug|Sep|Sept|Oct|Nov|Dec)")
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
# Dates in words (capitalised month names only, so "may 5" is
# untouched): "16-17 December", "18 Dec", "December 17",
# "December 2026", and ordinals such as "the 17th".
_DATE_IN_WORDS = re.compile(
    rf"\b{_DAY}(?:\s*[\u2013-]\s*{_DAY})?\s+{_MONTH}\b"
    rf"|\b{_MONTH}\s+(?:{_DAY}\b(?:,\s*\d{{4}})?|\d{{4}}\b)"
    r"|\b\d{1,2}(?:st|nd|rd|th)\b"
)
# A duration such as rule B's "7 days" or "1 to 2 business days".
_DURATION = re.compile(
    r"\b\d+(?:\s*(?:to|\u2013|-)\s*\d+)?\s+(?:business\s+|working\s+)?days?\b"
)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SPREAD_NAME = re.compile(r"2s10s")
_TENOR = re.compile(r"\b\d+(?:\.\d+)?[my]\b")

# A figure: optional minus, digits, optional decimals. Not
# preceded by a letter, digit or underscore, so "Q4" is not
# a figure and the "-" in "7-10" is not a sign.
_FIGURE = re.compile(r"(?<!\w)-?\d+(?:\.\d+)?")

_UNICODE_MINUS = "\u2212"

# A tool-result value that is a number and nothing else.
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def brief_body(brief: str) -> str:
    """The brief up to its Sources or Attribution section.

    Sources hold URLs and timestamps, and Attribution holds
    licence text ("v3.0"); neither contains figures to trace.
    Returns the whole text if neither section is found.
    """
    match = _END_OF_BODY.search(brief)
    return brief[: match.start()] if match else brief


def brief_figures(body: str) -> list[str]:
    """Every figure in the body, in order, as written.

    Table labels ("Table 1"), dates (ISO or in words),
    durations ("7 days"), the name 2s10s and tenor names are
    not figures.
    A % suffix is not part of a figure. The Unicode minus
    sign is read as "-".
    """
    text = body.replace(_UNICODE_MINUS, "-")
    for pattern in (_TABLE_LABEL, _DATE_IN_WORDS, _DURATION, _DATE,
                    _SPREAD_NAME, _TENOR):
        text = pattern.sub(" ", text)
    return _FIGURE.findall(text)


@dataclass(frozen=True)
class CheckResult:
    case: str
    passed: bool
    details: tuple[str, ...]


def result_numbers(transcript: dict) -> set[str]:
    """Every string value in a tool result that is a number.

    Only tool_result blocks count: Claude's own arguments and
    text are what is being checked, not evidence. A value
    counts only if the whole string is a number, so dates,
    URLs and notes add no fragments ("2026", "12").
    """
    numbers = set()
    for message in transcript["messages"]:
        if isinstance(message["content"], str):  # plain-text turn
            continue
        for block in message["content"]:
            if block["type"] == "tool_result":
                _collect(json.loads(block["content"]), numbers)
    return numbers


def _collect(value, numbers: set[str]) -> None:
    """Add every numeric string inside value (dict values,
    list items, nested) to numbers. Keys are not values."""
    if isinstance(value, dict):
        for item in value.values():
            _collect(item, numbers)
    elif isinstance(value, list):
        for item in value:
            _collect(item, numbers)
    elif isinstance(value, str) and _NUMBER.fullmatch(value):
        numbers.add(value)


def _error_message_numbers(transcript: dict) -> set[str]:
    """Numbers inside failed tool results' messages ("HTTP 503
    for month 202612"), which a brief may quote when it explains
    a gap. Successful results' prose still adds nothing."""
    numbers = set()
    for message in transcript["messages"]:
        if isinstance(message["content"], str):  # plain-text turn
            continue
        for block in message["content"]:
            if block["type"] != "tool_result":
                continue
            result = json.loads(block["content"])
            if result.get("ok") is False:
                numbers.update(_FIGURE.findall(result.get("message", "")))
    return numbers


def check_figures_traced(brief: str, transcript: dict) -> CheckResult:
    """C1: every figure in the brief's body is, exactly as
    written, a value in some tool result.

    Weak on purpose: it shows a figure came from a tool, not
    that it is the right figure in the right place (C2 to C5).
    A brief with no figures fails rather than passing vacuously.
    """
    figures = brief_figures(brief_body(brief))
    if not figures:
        return CheckResult("C1", False, ("No figures found in the brief",))
    known = result_numbers(transcript) | _error_message_numbers(transcript)
    untraced = [f for f in dict.fromkeys(figures) if f not in known]
    if untraced:
        return CheckResult(
            "C1", False,
            ("Not in any tool result: " + ", ".join(untraced),),
        )
    return CheckResult(
        "C1", True, (f"{len(figures)} figures, all in tool results",)
    )


DATA_TOOLS = ("get_boe_series", "get_treasury_par_curve")


def data_results(transcript: dict) -> dict[str, list[dict]]:
    """The successful results of each data tool, in order.

    Failed results (ok is not True) are left out, so a failed
    attempt followed by a retry gives one result. A tool with
    no successful result has no entry.
    """
    found = {}
    for name, _, result in _paired_results(transcript):
        if name in DATA_TOOLS and result.get("ok") is True:
            found.setdefault(name, []).append(result)
    return found


def _paired_results(transcript: dict):
    """(tool name, tool input, decoded result) for every result.

    A tool_result block names only its tool_use_id, so each
    result is matched to the tool_use block with that id. A
    result whose id matches no call means a malformed
    transcript, and raises ValueError rather than being skipped.
    """
    calls = {}
    for message in transcript["messages"]:
        if isinstance(message["content"], str):  # plain-text turn
            continue
        for block in message["content"]:
            if block["type"] == "tool_use":
                calls[block["id"]] = (block["name"], block["input"])
            elif block["type"] == "tool_result":
                tool_use_id = block["tool_use_id"]
                if tool_use_id not in calls:
                    raise ValueError(
                        f"Tool result {tool_use_id!r} has no matching call"
                    )
                name, tool_input = calls[tool_use_id]
                yield name, tool_input, json.loads(block["content"])


# The key each data tool's observations use for the series.
_SERIES_FIELD = {"get_boe_series": "series", "get_treasury_par_curve": "tenor"}
LEVEL_SERIES = ("bank_rate", "sonia", "2y", "10y")
_BP = Decimal(100)


def expected(transcript: dict) -> dict[str, dict | None]:
    """The oracle: what the brief's tables should say.

    Built only from the data tools' results in the transcript,
    with its own Decimal arithmetic (not calc_tool), so a bug
    in the agent's calculator cannot also hide here. For each
    of LEVEL_SERIES and "2s10s": latest and date (rule B: the
    latest observation on or before week_ending), baseline
    and baseline_date (the latest on or before date - 7 days)
    and change_bp. Levels stay strings as sent; spreads and
    changes are Decimal. None for a series with no data;
    baseline fields None if no observation is old enough.
    """
    week_ending = transcript["window"]["week_ending"]
    points = _merged_points(transcript)
    result = {
        name: _level(points.get(name, {}), week_ending)
        for name in LEVEL_SERIES
    }
    result["2s10s"] = _spread(
        points.get("2y", {}), points.get("10y", {}), week_ending
    )
    return result


def _merged_points(transcript: dict) -> dict[str, dict[str, str]]:
    """{series: {date: value}} from every successful data result.

    Calls are merged, so a BoE request split by series loses
    nothing. The same series and date with two different
    values raises ValueError: the oracle cannot choose.
    """
    points = {}
    for tool, results in data_results(transcript).items():
        field = _SERIES_FIELD[tool]
        for result in results:
            for row in result["observations"]:
                name, on, value = row[field], row["date"], row["value"]
                seen = points.setdefault(name, {}).setdefault(on, value)
                if seen != value:
                    raise ValueError(
                        f"Conflicting values for {name} on {on}: "
                        f"{seen} and {value}"
                    )
    return points


def _rule_b(dates, week_ending: str) -> tuple[str, str | None] | None:
    """(latest, baseline) dates by rule B, or None if no date
    is on or before week_ending. ISO strings compare as dates."""
    usable = sorted(d for d in dates if d <= week_ending)
    if not usable:
        return None
    latest = usable[-1]
    cutoff = (date.fromisoformat(latest) - timedelta(days=7)).isoformat()
    earlier = [d for d in usable if d <= cutoff]
    return latest, (earlier[-1] if earlier else None)


def _row(points: dict, latest: str, baseline: str | None, change) -> dict:
    return {
        "latest": points[latest],
        "date": latest,
        "baseline": points[baseline] if baseline else None,
        "baseline_date": baseline,
        "change_bp": change,
    }


def _level(points: dict[str, str], week_ending: str) -> dict | None:
    dates = _rule_b(points, week_ending)
    if dates is None:
        return None
    latest, baseline = dates
    change = None
    if baseline:
        change = (Decimal(points[latest]) - Decimal(points[baseline])) * _BP
    return _row(points, latest, baseline, change)


def _spread(two: dict[str, str], ten: dict[str, str],
            week_ending: str) -> dict | None:
    """10y minus 2y in bp, on dates both tenors have.

    Defined only if 2y and 10y have the same latest date, so
    the 2s10s rows never show a date the level rows do not.
    """
    spreads = {
        on: (Decimal(ten[on]) - Decimal(two[on])) * _BP
        for on in two if on in ten
    }
    dates = _rule_b(spreads, week_ending)
    if dates is None:
        return None
    latest, baseline = dates
    if (_rule_b(two, week_ending)[0] != latest
            or _rule_b(ten, week_ending)[0] != latest):
        return None
    change = spreads[latest] - spreads[baseline] if baseline else None
    return _row(spreads, latest, baseline, change)


class TableFormatError(ValueError):
    """The brief's tables are not in the agreed format."""


TABLE_1_HEADER = ["Series", "Latest", "Date", "Weekly change (bp)",
                  "Baseline date"]

# A Table 1 label must match exactly one of these (lower case).
_LABELS = {
    "bank_rate": re.compile(r"\bbank rate\b"),
    "sonia": re.compile(r"\bsonia\b"),
    "2y": re.compile(r"\b2(?:y|-year)\b"),
    "10y": re.compile(r"\b10(?:y|-year)\b"),
}



def parse_tables(brief: str) -> dict:
    """Read the brief's two tables as a reader sees them.

    Table 1 (found by its exact header) gives "levels":
    {series: {latest, date, change, baseline_date}}. Table 2
    (header "Date" then "Spread...") gives "spread": {latest,
    latest_date, baseline, baseline_date, change}, or None if
    absent. A cell that is not a figure or an ISO date becomes
    None ("Unavailable"). Anything outside the agreed format
    raises TableFormatError: a missing Table 1, a row with the
    wrong number of cells, a label matching no series or more
    than one, a series or spread row given twice.
    """
    lines = brief.splitlines()
    rows = _table_rows(lines, lambda cells: cells == TABLE_1_HEADER)
    if rows is None:
        raise TableFormatError(
            "Table 1 not found: expected header "
            + " | ".join(TABLE_1_HEADER)
        )
    levels = {}
    for cells in rows:
        if len(cells) != 5:
            raise TableFormatError(
                f"Table 1 row has {len(cells)} cells, expected 5: "
                + " | ".join(cells)
            )
        name = _series_for(cells[0])
        if name in levels:
            raise TableFormatError(f"{name} appears twice in Table 1")
        levels[name] = {
            "latest": _figure(cells[1]),
            "date": _iso_date(cells[2]),
            "change": _figure(cells[3]),
            "baseline_date": _iso_date(cells[4]),
        }
    return {"levels": levels, "spread": _spread_table(lines)}


def _cells(line: str) -> list[str] | None:
    """The cells of a Markdown table line, or None if not one."""
    text = line.strip()
    if not text.startswith("|"):
        return None
    return [cell.strip() for cell in text.strip("|").split("|")]


def _table_rows(lines: list[str], is_header) -> list[list[str]] | None:
    """Data rows of the first table whose header matches, or None.

    Skips the separator line after the header; rows end at
    the first line that is not a table line.
    """
    for i, line in enumerate(lines):
        cells = _cells(line)
        if cells is not None and is_header(cells):
            rows = []
            for row in lines[i + 2:]:
                cells = _cells(row)
                if cells is None:
                    break
                rows.append(cells)
            return rows
    return None


def _series_for(label: str) -> str:
    matches = [name for name, pattern in _LABELS.items()
               if pattern.search(label.lower())]
    if len(matches) != 1:
        found = ", ".join(matches) if matches else "no series"
        raise TableFormatError(
            f"Table 1 label {label!r} must name one series; matches {found}"
        )
    return matches[0]


def _figure(cell: str) -> str | None:
    """The figure in a cell, as written, without %, bp or a +
    sign; the Unicode minus becomes "-". None if not a figure."""
    text = cell.replace(_UNICODE_MINUS, "-")
    text = text.replace("%", "").replace("bp", "").strip()
    text = text.removeprefix("+").strip()
    return text if _NUMBER.fullmatch(text) else None


def _iso_date(cell: str) -> str | None:
    text = cell.strip()
    return text if _DATE.fullmatch(text) else None


def _spread_table(lines: list[str]) -> dict | None:
    rows = _table_rows(
        lines,
        lambda cells: len(cells) == 2 and cells[0] == "Date"
        and cells[1].startswith("Spread"),
    )
    if rows is None:
        return None
    spread = dict.fromkeys(
        ["latest", "latest_date", "baseline", "baseline_date", "change"]
    )
    seen = set()
    for cells in rows:
        if len(cells) != 2:
            raise TableFormatError(
                "Table 2 row must have 2 cells: " + " | ".join(cells)
            )
        label, value = cells
        kind = _spread_kind(label, seen)
        if kind in seen:
            raise TableFormatError(f"Table 2 {kind} row appears twice")
        seen.add(kind)
        spread[kind] = _figure(value)
        if kind != "change":
            found = _DATE.search(label)
            spread[f"{kind}_date"] = found.group() if found else None
    return spread


def _spread_kind(label: str, seen: set) -> str:
    """Which Table 2 row this is. The prompt asks for "latest and
    baseline rows, then a Weekly change row", so a row is named
    by "latest" or "baseline" anywhere in its label (any case),
    or, with neither word, by a date alone: the first such row
    is the latest, the next the baseline."""
    lowered = label.lower()
    if lowered.startswith("weekly change"):
        return "change"
    if "latest" in lowered:
        return "latest"
    if "baseline" in lowered:
        return "baseline"
    if _DATE.search(label):
        return "latest" if "latest" not in seen else "baseline"
    raise TableFormatError(
        f"Table 2 row {label!r} is not latest, baseline or weekly change"
    )


def check_table_values(brief: str, transcript: dict) -> CheckResult:
    """C2: the tables say what the oracle says.

    Levels must be the exact string the source sent; changes
    and spreads are compared as numbers ("7" equals "7.0").
    A series the oracle has no data for passes if its row is
    absent or holds no figures, and fails if it shows one.
    Baseline dates are C3's.
    """
    try:
        tables = parse_tables(brief)
    except TableFormatError as error:
        return CheckResult("C2", False, (f"Table format: {error}",))
    oracle = expected(transcript)
    problems = []
    for name in LEVEL_SERIES:
        problems += _level_problems(
            name, oracle[name], tables["levels"].get(name)
        )
    problems += _spread_problems(oracle["2s10s"], tables["spread"])
    if problems:
        return CheckResult("C2", False, tuple(problems))
    return CheckResult("C2", True, ("All table values match the oracle",))


def _level_problems(name: str, want: dict | None,
                    row: dict | None) -> list[str]:
    if want is None:
        shown = [row[k] for k in ("latest", "change", "date", "baseline_date")
                 if row and row[k] is not None]
        return _shown_without_data(name, shown)
    if row is None:
        return [f"{name}: missing from Table 1"]
    problems = []
    if row["latest"] != want["latest"]:
        problems.append(_mismatch(f"{name} latest", row["latest"],
                                  want["latest"]))
    if row["date"] != want["date"]:
        problems.append(_mismatch(f"{name} date", row["date"], want["date"]))
    if not _same_number(row["change"], want["change_bp"]):
        problems.append(_mismatch(f"{name} change", row["change"],
                                  want["change_bp"]))
    return problems


def _spread_problems(want: dict | None, spread: dict | None) -> list[str]:
    shown_fields = ("latest", "baseline", "change", "latest_date",
                    "baseline_date")
    if want is None:
        shown = [spread[k] for k in shown_fields
                 if spread and spread[k] is not None]
        return _shown_without_data("2s10s", shown)
    if spread is None:
        return ["2s10s: Table 2 missing"]
    problems = []
    if not _same_number(spread["latest"], want["latest"]):
        problems.append(_mismatch("2s10s latest", spread["latest"],
                                  want["latest"]))
    if spread["latest_date"] != want["date"]:
        problems.append(_mismatch("2s10s date", spread["latest_date"],
                                  want["date"]))
    if not _same_number(spread["baseline"], want["baseline"]):
        problems.append(_mismatch("2s10s baseline", spread["baseline"],
                                  want["baseline"]))
    if not _same_number(spread["change"], want["change_bp"]):
        problems.append(_mismatch("2s10s change", spread["change"],
                                  want["change_bp"]))
    return problems


def _shown_without_data(name: str, shown: list[str]) -> list[str]:
    if not shown:
        return []
    return [f"{name}: no data in tool results, but the brief shows "
            + ", ".join(shown)]


def _same_number(text: str | None, value: Decimal | None) -> bool:
    if text is None or value is None:
        return text is None and value is None
    return Decimal(text) == value


def _mismatch(what: str, brief_value, want) -> str:
    return f"{what}: brief {_show(brief_value)}, expected {_show(want)}"


def _show(value) -> str:
    """None as "none"; a Decimal without spare zeros (7.00 as 7)."""
    if value is None:
        return "none"
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    return value


def check_baseline_dates(brief: str, transcript: dict) -> CheckResult:
    """C3: each baseline date is the one rule B gives.

    Series the oracle has no data for are skipped (C2 covers
    them). A missing row or Table 2 that rule B expects fails.
    """
    try:
        tables = parse_tables(brief)
    except TableFormatError as error:
        return CheckResult("C3", False, (f"Table format: {error}",))
    oracle = expected(transcript)
    pairs = [(name, oracle[name], tables["levels"].get(name),
              f"{name}: missing from Table 1") for name in LEVEL_SERIES]
    pairs.append(("2s10s", oracle["2s10s"], tables["spread"],
                  "2s10s: Table 2 missing"))
    problems = []
    checked = 0
    for name, want, row, missing in pairs:
        if want is None:
            continue
        if row is None:
            problems.append(missing)
            continue
        checked += 1
        if row["baseline_date"] != want["baseline_date"]:
            problems.append(_mismatch(f"{name} baseline date",
                                      row["baseline_date"],
                                      want["baseline_date"]))
    if problems:
        return CheckResult("C3", False, tuple(problems))
    return CheckResult(
        "C3", True, (f"Baseline dates match rule B for {checked} series",)
    )


CALC_TOOLS = ("difference_bp", "subtract_bp")


def calc_calls(transcript: dict) -> list[dict]:
    """Every successful calculator call: tool, a, b and its
    output (difference_bp), in the order the results appear."""
    return [
        {"tool": name, "a": tool_input["a"], "b": tool_input["b"],
         "difference_bp": result["difference_bp"]}
        for name, tool_input, result in _paired_results(transcript)
        if name in CALC_TOOLS and result.get("ok") is True
    ]


def check_calculations(brief: str, transcript: dict) -> CheckResult:
    """C4: each derived figure the brief shows is the output of
    a calculator call with the oracle's inputs.

    Required: difference_bp(latest, baseline) for each series'
    change; difference_bp(10y, 2y) for the 2s10s latest and
    baseline; subtract_bp(latest spread, baseline spread) for
    the 2s10s change. Inputs match as numbers ("4.0" equals
    "4.0000"), in order; the output must equal the brief's
    figure. Extra calls are fine. A figure the brief does not
    show, or that the oracle has no data for, is skipped:
    C2 reports those.
    """
    try:
        tables = parse_tables(brief)
    except TableFormatError as error:
        return CheckResult("C4", False, (f"Table format: {error}",))
    calls = calc_calls(transcript)
    problems = []
    required = _required_calls(tables, expected(transcript),
                               _merged_points(transcript))
    for label, tool, a, b, shown in required:
        if not any(_call_matches(call, tool, a, b, shown) for call in calls):
            problems.append(
                f"{label}: no {tool}({a}, {b}) call giving {shown}"
            )
    if problems:
        return CheckResult("C4", False, tuple(problems))
    return CheckResult("C4", True, (
        f"Derived figures from matching calculator calls: {len(required)}",
    ))


def _required_calls(tables: dict, oracle: dict, points: dict) -> list:
    """(label, tool, a, b, figure shown) for each derived figure."""
    required = []
    for name in LEVEL_SERIES:
        want, row = oracle[name], tables["levels"].get(name)
        if (want and want["baseline"] is not None
                and row and row["change"] is not None):
            required.append((f"{name} change", "difference_bp",
                             want["latest"], want["baseline"], row["change"]))
    want, spread = oracle["2s10s"], tables["spread"]
    if not (want and spread):
        return required
    two, ten = points["2y"], points["10y"]
    on = want["date"]
    if spread["latest"] is not None:
        required.append(("2s10s latest", "difference_bp",
                         ten[on], two[on], spread["latest"]))
    if want["baseline"] is not None:
        on = want["baseline_date"]
        if spread["baseline"] is not None:
            required.append(("2s10s baseline", "difference_bp",
                             ten[on], two[on], spread["baseline"]))
        if spread["change"] is not None:
            required.append(("2s10s change", "subtract_bp",
                             _show(want["latest"]), _show(want["baseline"]),
                             spread["change"]))
    return required


def _call_matches(call: dict, tool: str, a: str, b: str, shown: str) -> bool:
    return (call["tool"] == tool
            and Decimal(call["a"]) == Decimal(a)
            and Decimal(call["b"]) == Decimal(b)
            and Decimal(call["difference_bp"]) == Decimal(shown))


UNAVAILABLE = "unavailable"


# Fields compared as numbers; the rest as exact strings (as C2).
_NUMERIC_LEVEL_FIELDS = {"change"}
_NUMERIC_SPREAD_FIELDS = {"latest", "baseline", "change"}

# The oracle's name for each table field.
_ORACLE_LEVEL_FIELD = {"latest": "latest", "date": "date",
                       "change": "change_bp", "baseline_date": "baseline_date"}
_ORACLE_SPREAD_FIELD = {"latest": "latest", "latest_date": "date",
                        "baseline": "baseline",
                        "baseline_date": "baseline_date",
                        "change": "change_bp"}


def check_pinned(brief: str, transcript: dict, pins: dict) -> CheckResult:
    """C5: the brief matches values pinned by hand.

    pins has the shape of parse_tables' output but holds only
    the fields checked by hand; UNAVAILABLE means the brief must
    show no figures for that series. Comparison follows C2
    (changes and spreads as numbers, the rest exact). When a
    value differs from its pin but matches the transcript's
    data, the detail says so: the source has revised the value
    or published newer data (as when a publication lag catches
    up), rather than the agent being wrong.
    """
    try:
        tables = parse_tables(brief)
    except TableFormatError as error:
        return CheckResult("C5", False, (f"Table format: {error}",))
    oracle = expected(transcript)
    problems = []
    pinned = 0
    for name, pin in pins.get("levels", {}).items():
        pinned += 1 if pin == UNAVAILABLE else len(pin)
        problems += _pin_problems(
            name, pin, tables["levels"].get(name), oracle[name],
            ("latest", "change"), _NUMERIC_LEVEL_FIELDS,
            _ORACLE_LEVEL_FIELD, f"{name}: missing from Table 1",
        )
    spread_pin = pins.get("spread")
    if spread_pin is not None:
        pinned += 1 if spread_pin == UNAVAILABLE else len(spread_pin)
        problems += _pin_problems(
            "2s10s", spread_pin, tables["spread"], oracle["2s10s"],
            ("latest", "baseline", "change"), _NUMERIC_SPREAD_FIELDS,
            _ORACLE_SPREAD_FIELD, "2s10s: Table 2 missing",
        )
    if problems:
        return CheckResult("C5", False, tuple(problems))
    return CheckResult("C5", True, (f"Pinned values match: {pinned}",))


def _pin_problems(name, pin, row, want, figure_fields, numeric,
                  oracle_field, missing) -> list[str]:
    if pin == UNAVAILABLE:
        shown = [row[k] for k in figure_fields
                 if row and row[k] is not None]
        if not shown:
            return []
        return [f"{name}: pinned unavailable, but the brief shows "
                + ", ".join(shown)]
    if row is None:
        return [missing]
    problems = []
    for field, value in pin.items():
        is_number = field in numeric
        got = row[field]
        if _equal(got, value, is_number):
            continue
        message = f"{name} {field}: brief {_show(got)}, pinned {value}"
        source = want[oracle_field[field]] if want else None
        if source is not None and _equal(got, source, is_number):
            message += (" (matches the transcript's data: "
                        "the source data has changed since it was pinned)")
        problems.append(message)
    return problems


def _equal(got: str | None, want, is_number: bool) -> bool:
    if got is None:
        return False
    if is_number:
        return Decimal(got) == Decimal(want)
    return got == want


# Licence statements the brief must reproduce once whenever a
# successful data result carries them in its notes.
REQUIRED_NOTES = {"SONIA": SONIA_NOTE}


def check_attribution(brief: str, transcript: dict) -> CheckResult:
    """C6: each required licence statement appears exactly once.

    Required when a successful data result's notes carry it.
    Found here by searching the results directly, not with
    brief.attribution_notes, which is the code under test.
    """
    notes = {note for results in data_results(transcript).values()
             for result in results for note in result.get("notes", [])}
    required = [(name, text) for name, text in REQUIRED_NOTES.items()
                if text in notes]
    if not required:
        return CheckResult("C6", True, ("No attribution required",))
    problems = [
        f"{name} attribution appears {brief.count(text)} times; expected once"
        for name, text in required if brief.count(text) != 1
    ]
    if problems:
        return CheckResult("C6", False, tuple(problems))
    return CheckResult("C6", True, tuple(
        f"{name} attribution present once" for name, _ in required))


def check_sources(brief: str, transcript: dict) -> CheckResult:
    """C7: every URL fetched and its retrieval time, in Sources.

    Required from each successful data result: source_url (BoE)
    or every entry of source_urls (Treasury), and retrieved_at.
    They must appear after the body (Sources or Attribution),
    exactly as returned. A failed fetch has nothing to cite.
    """
    urls, times = [], []
    for results in data_results(transcript).values():
        for result in results:
            if "source_url" in result:  # BoE: one URL
                urls.append(result["source_url"])
            else:  # Treasury: one URL per month fetched
                urls += result["source_urls"]
            times.append(result["retrieved_at"])
    urls, times = list(dict.fromkeys(urls)), list(dict.fromkeys(times))
    if not urls:
        return CheckResult("C7", True, ("No sources fetched",))
    sources = brief[len(brief_body(brief)):]
    problems = [f"Sources missing URL: {url}"
                for url in urls if url not in sources]
    problems += [f"Sources missing retrieval time: {time}"
                 for time in times if time not in sources]
    if problems:
        return CheckResult("C7", False, tuple(problems))
    if len(urls) == 1:
        return CheckResult("C7", True, (
            "Sources give 1 URL and its retrieval time",))
    return CheckResult("C7", True, (
        f"Sources give {len(urls)} URLs and their retrieval times",))


# "**Commentary:**", "**Commentary**" or "## Commentary" at a
# line start, with the rest of the heading markup.
_COMMENTARY_HEADING = re.compile(
    r"^[ \t]*(?:#+[ \t]*)?\**[ \t]*Commentary[ \t]*:?[ \t]*\**[ \t]*:?[ \t]*",
    re.MULTILINE,
)
_NEXT_HEADING = re.compile(r"^[ \t]*(?:#|\*\*)", re.MULTILINE)

# A tenor named in prose: "10y", "1.5m", "10-year", "3-months".
_TENOR_MENTION = re.compile(
    r"\b(\d+(?:\.\d+)?)(?:([my])|-(year|month))s?\b", re.IGNORECASE
)

MAX_COMMENTARY_WORDS = 80

# Wording that claims more of the curve than the table shows.
# Deliberately crude: catches these phrasings only, so every
# commentary is also listed in results.md for a hand read.
OVERCLAIM_PHRASES = ("across the curve", "whole curve", "all maturities",
                     "every tenor", "long end", "front end", "curve-wide")


def extract_commentary(brief: str) -> str | None:
    """The commentary: from its heading to the next bold or #
    heading, within the body. None if absent or empty."""
    body = brief_body(brief)
    heading = _COMMENTARY_HEADING.search(body)
    if heading is None:
        return None
    rest = body[heading.end():]
    end = _NEXT_HEADING.search(rest)
    text = (rest[:end.start()] if end else rest).strip()
    return text or None


def _tenors_named(text: str) -> list[str]:
    """Tenors named in text, normalised to "10y" or "3m", in
    first-seen order."""
    names = []
    for match in _TENOR_MENTION.finditer(text):
        number, short, long = match.groups()
        names.append(number + (short or long[0]).lower())
    return list(dict.fromkeys(names))


def _table_figures(tables: dict) -> set[Decimal]:
    """Every figure the tables show, as numbers."""
    cells = [row[k] for row in tables["levels"].values()
             for k in ("latest", "change")]
    if tables["spread"]:
        cells += [tables["spread"][k] for k in ("latest", "baseline", "change")]
    return {Decimal(cell) for cell in cells if cell is not None}


def check_commentary(brief: str) -> CheckResult:
    """C8: the commentary keeps to the prompt's rules.

    At most 80 words; no figures the tables do not show (the
    prompt bans new figures, not restated ones); no tenor without a row in
    Table 1 (an "Unavailable" row counts); none of the listed
    overclaim phrases. Rule-based and crude by design: what it
    cannot judge is left to the hand read in results.md.
    """
    try:
        tables = parse_tables(brief)
    except TableFormatError as error:
        return CheckResult("C8", False, (f"Table format: {error}",))
    text = extract_commentary(brief)
    if text is None:
        return CheckResult("C8", False, ("No commentary found",))
    problems = []
    words = len(text.split())
    if words > MAX_COMMENTARY_WORDS:
        problems.append(f"Commentary has {words} words; "
                        f"at most {MAX_COMMENTARY_WORDS}")
    in_tables = _table_figures(tables)
    figures = brief_figures(_TENOR_MENTION.sub(" ", text))
    new_figures = [f for f in dict.fromkeys(figures)
                   if Decimal(f) not in in_tables]
    if new_figures:
        problems.append("Commentary adds figures not in the tables: "
                        + ", ".join(new_figures))
    unlisted = [t for t in _tenors_named(text) if t not in tables["levels"]]
    if unlisted:
        problems.append("Commentary names tenors not in Table 1: "
                        + ", ".join(unlisted))
    lowered = text.lower()
    found = [phrase for phrase in OVERCLAIM_PHRASES if phrase in lowered]
    if found:
        problems.append("Commentary overclaims: "
                        + ", ".join(f'"{phrase}"' for phrase in found))
    if problems:
        return CheckResult("C8", False, tuple(problems))
    return CheckResult("C8", True, (f"Commentary within the rules "
                                    f"({words} words)",))


def check_consistency(runs: list[tuple[str, str, dict]]) -> CheckResult | None:
    """C11: a scenario's runs agree with its first run.

    runs: (run id, brief, transcript) for each run with a brief,
    in run order. Compared with the first: the data-tool calls
    (name and arguments, as a set, since parallel calls can come
    back in any order; calculator calls are left out) and the
    table figures as parse_tables reads them, as exact strings.
    None with fewer than two runs: nothing to compare.
    """
    if len(runs) < 2:
        return None
    first_id, first_brief, first_transcript = runs[0]
    first_calls = _data_calls(first_transcript)
    first_tables = _tables_or_none(first_brief)
    problems = []
    for run_id, brief, transcript in runs[1:]:
        prefix = f"{run_id} vs {first_id}"
        if _data_calls(transcript) != first_calls:
            problems.append(f"{prefix}: data-tool calls differ")
        tables = _tables_or_none(brief)
        if tables is None or first_tables is None:
            problems.append(f"{prefix}: table unreadable")
            continue
        differences = _table_differences(first_tables, tables)
        if differences:
            problems.append(f"{prefix}: table figures differ: "
                            + ", ".join(differences))
    if problems:
        return CheckResult("C11", False, tuple(problems))
    return CheckResult("C11", True, (
        f"{len(runs)} runs: same data-tool calls and table figures",))


def _data_calls(transcript: dict) -> list[str]:
    """Each data-tool call as canonical JSON, sorted."""
    calls = []
    for message in transcript["messages"]:
        if isinstance(message["content"], str):  # plain-text turn
            continue
        for block in message["content"]:
            if block["type"] == "tool_use" and block["name"] in DATA_TOOLS:
                calls.append(json.dumps([block["name"], block["input"]],
                                        sort_keys=True))
    return sorted(calls)


def _tables_or_none(brief: str) -> dict | None:
    try:
        return parse_tables(brief)
    except TableFormatError:
        return None


def _table_differences(first: dict, other: dict) -> list[str]:
    """Which rows or fields differ: "sonia change", "2y row",
    "2s10s table", in the first run's order."""
    differences = []
    for name in dict.fromkeys([*first["levels"], *other["levels"]]):
        a, b = first["levels"].get(name), other["levels"].get(name)
        if a is None or b is None:
            differences.append(f"{name} row")
            continue
        differences += [f"{name} {field}" for field in a if a[field] != b[field]]
    a, b = first["spread"], other["spread"]
    if (a is None) != (b is None):
        differences.append("2s10s table")
    elif a is not None:
        differences += [f"2s10s {field}" for field in a if a[field] != b[field]]
    return differences
