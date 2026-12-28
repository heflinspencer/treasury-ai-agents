import re
from datetime import date, datetime, timezone
import xml.etree.ElementTree as ET
import httpx2
from zoneinfo import ZoneInfo

TREASURY_BASE = (
    "https://home.treasury.gov/resource-center/data-chart-center"
    "/interest-rates/pages/xml"
)
USER_AGENT = (
    "treasury-ai-agents/0.1 "
    "(+https://github.com/heflinspencer/treasury-ai-agents)"
     )     # same value as in boe_tool.py
TIMEOUT_SECONDS = 10  # same value as in boe_tool.py

TREASURY_TZ = ZoneInfo("America/New_York")


class SourceDataError(Exception):
    """error_type says what went wrong; status is the HTTP status, if any."""

    def __init__(
        self, error_type: str, message: str, status: int | None = None
    ):
        super().__init__(message)
        self.error_type = error_type
        self.status = status


def months_in_range(
        start_date: str,
        end_date: str,
) -> list[str]:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    year, month = start.year, start.month
    months = []

    while (year, month) <= (end.year, end.month):
        months.append(f"{year}{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


_TENOR_FIELD = re.compile(r"BC_(\d+(?:_\d+)?)(MONTH|YEAR)")
_VALUE = re.compile(r"-?\d+(?:\.\d+)?")



def tenor_name(field: str) -> str | None:
    match = _TENOR_FIELD.fullmatch(field)
    if match is None:
        return None
    number = match.group(1).replace("_", ".")
    unit = match.group(2)
    suffix = {"MONTH": "m", "YEAR": "y"}[unit]
    return number + suffix


def parse_treasury_xml(xml_text: str) -> dict:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SourceDataError(
            "parse_failed",
            f"Response is not well-formed XML: {exc}",
        ) from exc
    observations = []
    skipped = set()
    for props in root.findall(".//{*}properties"):
        row_date = None
        fields = []
        for child in props:
            name = child.tag.rpartition("}")[2]
            if name == "NEW_DATE":
                try:
                    row_date = datetime.fromisoformat(
                        child.text or ""
                    ).date().isoformat()
                except ValueError as exc:
                    raise SourceDataError(
                        "parse_failed",
                        f"Unreadable NEW_DATE {child.text!r}.",
                    ) from exc
            elif name.startswith("BC_"):
                fields.append((name, child.text))
        if row_date is None:
            raise SourceDataError(
                "parse_failed",
                "Entry has no NEW_DATE.",
            )
        for name, value in fields:
            tenor = tenor_name(name)
            if tenor is None:
                if name != "BC_30YEARDISPLAY":
                    skipped.add(name)
                continue
            if value is None or not _VALUE.fullmatch(value):
                raise SourceDataError(
                    "parse_failed",
                    f"Unexpected value {value!r} "
                    f"for {name} on {row_date}.",
                )
            observations.append({
                "tenor": tenor,
                "field": name,
                "date": row_date,
                "value": value,
                "unit": "percent",
            })

    return {"observations": observations, "skipped_fields": sorted(skipped)}

def check_dates_in_month(observations: list[dict], month: str) -> None:
    """Raise SourceDataError if any row falls outside month (YYYYMM)."""
    prefix = f"{month[:4]}-{month[4:]}"
    for row in observations:
        if row["date"][:7] != prefix:
            raise SourceDataError(
                "parse_failed",
                f"Feed returned {row['date']} for requested month {month}.",
            )
        

MAX_RANGE_DAYS = 366
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _parse_date(value, name: str) -> date:
    """Return value as a date, or raise invalid_input."""
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        raise SourceDataError(
            "invalid_input",
            f"{name} must be a string in YYYY-MM-DD format.",
        )
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise SourceDataError(
            "invalid_input",
            f"{name} is not a real date: {value}.",
        )


_TENOR = re.compile(r"\d+(?:\.\d+)?[my]")


def _check_tenors(tenors) -> None:
    """Raise invalid_input unless tenors is None or a valid list."""
    if tenors is None:
        return
    if not isinstance(tenors, list):
        raise SourceDataError(
            "invalid_input",
            "tenors must be a list such as ['2y', '10y'], "
            "or omitted for all tenors.",
        )
    if not tenors:
        raise SourceDataError(
            "invalid_input",
            "tenors is empty; omit it to get all tenors.",
        )
    for name in tenors:
        if not isinstance(name, str) or not _TENOR.fullmatch(name):
            raise SourceDataError(
                "invalid_input",
                f"Invalid tenor {name!r}; use names such as "
                "'1m', '1.5m', '10y'.",
            )
    dupes = sorted({t for t in tenors if tenors.count(t) > 1})
    if dupes:
        raise SourceDataError(
            "invalid_input",
            f"Duplicate tenors: {', '.join(dupes)}.",
        )


def validate_treasury_inputs(
    start_date: str,
    end_date: str,
    tenors: list[str] | None = None,
) -> None:
    """Raise SourceDataError(invalid_input) for bad tool inputs."""
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise SourceDataError(
            "invalid_input",
            f"start_date {start_date} is after end_date {end_date}.",
        )
    if (end - start).days > MAX_RANGE_DAYS:
        raise SourceDataError(
            "invalid_input",
            f"Range is over {MAX_RANGE_DAYS} days; "
            "request a shorter window.",
        )
    
    _check_tenors(tenors)

def build_treasury_url(month: str) -> str:
    """Return the feed URL for one YYYYMM month."""
    return (
        f"{TREASURY_BASE}?data=daily_treasury_yield_curve"
        f"&field_tdr_date_value_month={month}"
    )


def fetch_treasury_xml(month: str) -> str:
    """Return the feed text for one month, or raise SourceDataError."""
    url = build_treasury_url(month)
    try:
        response = httpx2.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
    except httpx2.HTTPError as exc:
        raise SourceDataError(
            "fetch_failed", f"Request to Treasury failed: {exc}."
        )
    if response.status_code != 200:
        raise SourceDataError(
            "fetch_failed",
            f"Treasury returned HTTP {response.status_code} "
            f"for month {month}.",
            status=response.status_code,
        )
    if "<feed" not in response.text[:500]:
        raise SourceDataError(
            "parse_failed",
            "Treasury response is not the expected XML feed.",
        )
    return response.text


def treasury_today(now: datetime) -> date:
    """Return the New York date at the moment now (timezone-aware)."""
    return now.astimezone(TREASURY_TZ).date()


def split_future_months(
    months: list[str], today: date
) -> tuple[list[str], list[str]]:
    """Split YYYYMM months into (to_fetch, future) relative to today."""
    current = f"{today.year}{today.month:02d}"
    to_fetch = [m for m in months if m <= current]
    future = [m for m in months if m > current]
    return to_fetch, future


TREASURY_SOURCE = "US Treasury daily par yield curve rates"


def _check_tenors_available(
    tenors: list[str] | None, rows: list[dict]
) -> None:
    """Raise invalid_input if a requested tenor is not in rows."""
    available = list(dict.fromkeys(row["tenor"] for row in rows))
    if tenors is None or not available:
        return
    missing = [t for t in tenors if t not in available]
    if missing:
        raise SourceDataError(
            "invalid_input",
            f"Tenors not in the Treasury feed: {', '.join(missing)}. "
            f"Available: {', '.join(available)}.",
        )


def _par_curve(
    start_date: str,
    end_date: str,
    tenors: list[str] | None,
    now: datetime,
) -> dict:
    """Build the tool result, or raise SourceDataError."""
    validate_treasury_inputs(start_date, end_date, tenors)
    rows = []
    skipped = set()
    urls = []
    months = months_in_range(start_date, end_date)
    today = treasury_today(now)
    to_fetch, future = split_future_months(months, today)
    for month in to_fetch:
        parsed = parse_treasury_xml(fetch_treasury_xml(month))
        check_dates_in_month(parsed["observations"], month)
        rows.extend(parsed["observations"])
        skipped.update(parsed["skipped_fields"])
        urls.append(build_treasury_url(month))

    _check_tenors_available(tenors, rows)
    wanted = None if tenors is None else set(tenors)
    observations = [
        row for row in rows
        if start_date <= row["date"] <= end_date
        and (wanted is None or row["tenor"] in wanted)
    ]

    notes = []
    if future:
        names = ", ".join(f"{m[:4]}-{m[4:]}" for m in future)
        notes.append(
            f"Not requested: {names}, after the current month in "
            f"New York ({today:%Y-%m}); not yet published by "
            "Treasury."
        )
    if to_fetch and not observations:
        notes.append(
            f"No observations between {start_date} and {end_date}; "
            "Treasury publishes on US business days only."
        )
    return {
        "ok": True,
        "source": TREASURY_SOURCE,
        "source_urls": urls,
        "retrieved_at": now.isoformat(timespec="seconds"),
        "observations": observations,
        "skipped_fields": sorted(skipped),
        "notes": notes,
    }


def get_treasury_par_curve(
    start_date: str,
    end_date: str,
    tenors: list[str] | None = None,
) -> dict:
    """Tool entry point: US Treasury par yield curve rates.

    Returns a dict with ok True and observations, or ok False
    with error_type and message. Never raises SourceDataError.
    """
    now = datetime.now(timezone.utc)
    try:
        return _par_curve(start_date, end_date, tenors, now)
    except SourceDataError as exc:
        return {
            "ok": False,
            "error_type": exc.error_type,
            "message": str(exc),
        }
