from datetime import date
from urllib.parse import urlencode
import httpx2

SERIES_CODES = {
    "bank_rate": "IUDBEDR",
    "sonia": "IUDSOIA",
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
    except ValueError:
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
            headers={"User-Agent": USER_AGENT}
        )
    except httpx2.HTTPError as e:
        return _error(
            "fetch_failed",
            f"Request failed: {type(e).__name__}.",
        )
    
    if r.status_code != 200:
        return _error(
            "fetch_failed",
            f"HTTP status {r.status_code}."
        )
    
    if "<Envelope" not in r.text[:500]:
        return _error(
            "parse_failed",
            "Response is not the expected XML.",
        )
    
    return r.text