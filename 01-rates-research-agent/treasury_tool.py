import re
from datetime import date


class SourceDataError(Exception):
    def __init__(self, error_type: str, message: str):
        super().__init__(message)
        self.error_type = error_type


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


def tenor_name(field: str) -> str | None:
    match = _TENOR_FIELD.fullmatch(field)
    if match is None:
        return None
    number = match.group(1).replace("_", ".")
    unit = match.group(2)
    suffix = {"MONTH": "m", "YEAR": "y"}[unit]
    return number + suffix

    

        
