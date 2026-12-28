"""US Treasury par yields for one day, fetched with Project 1's code."""

import sys
from datetime import date, timedelta
from pathlib import Path

# Appended, not inserted first, so this folder's own files always win
PROJECT_1 = Path(__file__).resolve().parents[1] / "01-rates-research-agent"
sys.path.append(str(PROJECT_1))

from treasury_tool import (  # noqa: E402, F401
    TREASURY_SOURCE,
    SourceDataError,
    build_treasury_url,
    check_dates_in_month,
    fetch_treasury_xml,
    parse_treasury_xml,
    treasury_today,
)


def tenor_years(name: str) -> float:
    """'6m' is 0.5 and '10y' is 10.0."""
    number = float(name[:-1])
    return number / 12 if name.endswith("m") else number


def par_curve_on(day: date, today: date) -> dict[str, str]:
    """Par yields in percent by tenor, exactly as Treasury publishes them.

    today is the date in New York. If there is no curve for day, raises
    SourceDataError naming the nearest earlier date. It never returns
    another day's curve: that would look normal and be wrong.
    """
    if day > today:
        raise SourceDataError(
            "invalid_input",
            f"{day} is in the future: it is {today} in New York.",
        )
    rows = _month_rows(day, today)
    par = {r["tenor"]: r["value"] for r in rows if r["date"] == str(day)}
    if par:
        return par
    raise SourceDataError(
        "no_data",
        f"Treasury has no curve for {day}: {_why_missing(day, today)}. "
        f"{_nearest_earlier(day, today, rows)}",
    )


def _why_missing(day: date, today: date) -> str:
    if day.weekday() >= 5:
        return f"it is a {day:%A}"
    if day == today:
        return "it is not published yet, or today is a US holiday"
    return "probably a US holiday"


def _nearest_earlier(day: date, today: date, rows: list[dict]) -> str:
    """A sentence naming the last date before day that has a curve."""
    earlier = [r["date"] for r in rows if r["date"] < str(day)]
    if not earlier:
        last_month = day.replace(day=1) - timedelta(days=1)
        earlier = [r["date"] for r in _month_rows(last_month, today)]
    if not earlier:
        return "There is no earlier curve in that month or the one before."
    return f"The nearest earlier curve is {max(earlier)}."


def _month_rows(day: date, today: date) -> list[dict]:
    """Every published yield in day's month.

    Treasury answers 404 for a month it has no data for. In the current
    month that means nothing is published yet, so there are no rows. In
    an older month it is an error: the address may have moved.
    """
    month = f"{day:%Y%m}"
    try:
        xml = _fetch(month)
    except SourceDataError as exc:
        if exc.status == 404 and month == f"{today:%Y%m}":
            return []
        raise
    rows = parse_treasury_xml(xml)["observations"]
    check_dates_in_month(rows, month)
    return rows


def _fetch(month: str) -> str:
    """The feed for one month, tried once more if the fetch fails."""
    try:
        return fetch_treasury_xml(month)
    except SourceDataError as exc:
        if exc.error_type != "fetch_failed":
            raise
    try:
        return fetch_treasury_xml(month)
    except SourceDataError as exc:
        raise SourceDataError(
            exc.error_type,
            f"Treasury's rates are unavailable after two tries: {exc}",
            status=exc.status,
        ) from exc
