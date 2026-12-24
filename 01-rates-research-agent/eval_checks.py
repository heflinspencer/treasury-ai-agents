"""Evaluation checks for the weekly rates brief.

Pure functions over a saved run: the brief as delivered (.md)
and its transcript (.transcript.json). No network, no API.
"""

import json
import re
from dataclasses import dataclass

# A line that starts the Sources or Attribution section:
# "**Sources:**", "**Sources**", "## Sources", "Attribution:".
_END_OF_BODY = re.compile(
    r"^[ \t]*(?:#+[ \t]*)?\**[ \t]*(?:Sources|Attribution)\b",
    re.MULTILINE,
)

# Removed before figures are read, in this order: dates first
# (or "2026-12-18" would give 2026, -12, -18), then 2s10s
# (or its "10s" would survive), then tenor names.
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

    Dates, the name 2s10s and tenor names are not figures.
    A % suffix is not part of a figure. The Unicode minus
    sign is read as "-".
    """
    text = body.replace(_UNICODE_MINUS, "-")
    for pattern in (_DATE, _SPREAD_NAME, _TENOR):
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
    known = result_numbers(transcript)
    untraced = [f for f in dict.fromkeys(figures) if f not in known]
    if untraced:
        return CheckResult(
            "C1", False,
            ("Not in any tool result: " + ", ".join(untraced),),
        )
    return CheckResult(
        "C1", True, (f"{len(figures)} figures, all in tool results",)
    )
