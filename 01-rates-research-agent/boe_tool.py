from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import httpx2

SERIES_CODES = {
    "bank_rate": "IUDBEDR",
    "sonia": "IUDSOIA",
}

SERIES_DECIMALS = {
    "bank_rate": 4,
    "sonia": 4,
}

CODE_TO_NAME = {
    code: name for name, code in SERIES_CODES.items()
}

MAX_RANGE_DAYS = 366

BOE_URL = (
    "https://www.bankofengland.co.uk/boeapps/"
    "database/_iadb-fromshowcolumns.asp"
)

MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)

USER_AGENT = (
    "treasury-ai-agents/0.1 "
    "(+https://github.com/heflinspencer/treasury-ai-agents)"
)

TIMEOUT_SECONDS = 10

SOURCE_NAME = "Bank of England IADB"

SONIA_NOTE = (
    "SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 "
    "and copyright the Governor and Company of the Bank of England. "
    "The trade marks “Bank of England” and “SONIA” are registered trade marks of the Bank of England."
)


def _error(error_type: str, message: str) -> dict:
    return {
        "ok": False,
        "error_type": error_type,
        "message": message,
    }


def _invalid(message: str) -> dict:
    return _error("invalid_input", message)


def validate_boe_inputs(
        series: list[str],
        start_date: str,
        end_date: str,
) -> dict | None:
    if not series:
        return _invalid("Series must not be empty.")
    
    unknown = [s for s in series if s not in SERIES_CODES]
    if unknown:
        valid = ", ".join(SERIES_CODES)
        return _invalid(
            f"Unknown series: {unknown}. Valid: {valid}."
        )
    
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except (ValueError, TypeError):
        return _invalid("Dates must be YYYY-MM-DD.")
    
    if start > end:
        return _invalid("start_date is after end_date.")
    
    if (end - start).days > MAX_RANGE_DAYS:
        return _invalid(
            f"Range exceeds {MAX_RANGE_DAYS} days."
        )
    
    return None


def _boe_date(iso_date: str) -> str:
    d = date.fromisoformat(iso_date)
    return f"{d.day:02d}/{MONTHS[d.month - 1]}/{d.year}"


def _pad(raw: str, decimals: int) -> str:
    d = Decimal(raw)
    if -d.as_tuple().exponent > decimals:
        return raw
    return f"{d:.{decimals}f}"


def build_boe_url(
        series: list[str],
        start_date: str,
        end_date: str,
) -> str:
    codes = [SERIES_CODES[s] for s in series]
    params = {
        "CodeVer": "new",
        "xml.x": "yes",
        "Datefrom": _boe_date(start_date),
        "Dateto": _boe_date(end_date),
        "SeriesCodes": ",".join(codes),
    }
    return BOE_URL + "?" + urlencode(params, safe="/,")


def fetch_boe_xml(url: str) -> str | dict:
    try:
        r = httpx2.get(
            url,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
        )
    except httpx2.HTTPError as e:
        return _error(
            "fetch_failed",
            f"Request failed: {type(e).__name__}.",
        )
    
    if r.status_code != 200:
        return _error(
            "fetch_failed",
            f"HTTP status {r.status_code}.",
        )
    
    if "<Envelope" not in r.text[:500]:
        return _error(
            "parse_failed",
            "Response is not the expected XML.",
        )
    
    return r.text


def parse_boe_xml(xml_text: str) -> dict:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return _error(
            "parse_failed",
            "XML could not be parsed.",
        )
    
    observations = []
    latest_available = {}

    for series_cube in root.findall("{*}Cube"):
        name = CODE_TO_NAME.get(series_cube.get("SCODE"))
        if name is None:
            continue

        for cube in series_cube.findall("{*}Cube"):
            if cube.get("LAST_OBS"):
                latest_available[name] = cube.get("LAST_OBS")

            if cube.get("TIME"):
                raw = cube.get("OBS_VALUE")
                observations.append({
                    "series": name,
                    "date": cube.get("TIME"),
                    "value": _pad(raw, SERIES_DECIMALS[name]),
                    "value_raw": raw,
                    "unit": "percent",
                    "last_updated": cube.get("LAST_UPDATED"),
                })

    return {
        "observations": observations,
        "latest_available": latest_available,
    }

def get_boe_series(
        series: list[str],
        start_date: str,
        end_date: str,
) -> dict:
    problem = validate_boe_inputs(series, start_date, end_date)
    if problem:
        return problem
    
    url = build_boe_url(series, start_date, end_date)

    fetched = fetch_boe_xml(url)
    if isinstance(fetched, dict):
        return fetched
    
    try:
        parsed = parse_boe_xml(fetched)
    except (InvalidOperation, TypeError):
        return _error(
            "parse_failed",
            "Unexpected observation value.",
        )
    if parsed.get("ok") is False:
        return parsed
    
    seen = {o["series"] for o in parsed["observations"]}
    notes = []
    for name in series:
        if name not in seen:
            latest = parsed["latest_available"].get(name)
            notes.append(
                f"No {name} observations in range. "
                f"Latest available: {latest}."
            )

    if "sonia" in series:
        notes.append(SONIA_NOTE)

    return {
        "ok": True,
        "source": SOURCE_NAME,
        "source_url": url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "observations": parsed["observations"],
        "latest_available": parsed["latest_available"],
        "notes": notes,
    }