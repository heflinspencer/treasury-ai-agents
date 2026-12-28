import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from datetime import date, datetime, timezone

import httpx2

from treasury_tool import (
    SourceDataError,
    check_dates_in_month,
    parse_treasury_xml,
    tenor_name,
    months_in_range,
    validate_treasury_inputs,
    TIMEOUT_SECONDS,
    USER_AGENT,
    build_treasury_url,
    fetch_treasury_xml,
    split_future_months,
    treasury_today,
    _par_curve,
    get_treasury_par_curve,
)

FIXTURES = Path(__file__).parent / "fixtures"
ATOM = "http://www.w3.org/2005/Atom"
D = "http://schemas.microsoft.com/ado/2007/08/dataservices"
M = D + "/metadata"
DAY = "<d:NEW_DATE>2026-11-02T00:00:00</d:NEW_DATE>"
NOV_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center"
    "/interest-rates/pages/xml?data=daily_treasury_yield_curve"
    "&field_tdr_date_value_month=202611"
)


def make_feed(*bodies):
    entries = "".join(
        "<entry><content><m:properties>"
        + body
        + "</m:properties></content></entry>"
        for body in bodies
    )
    return (
        f'<feed xmlns="{ATOM}" xmlns:d="{D}" xmlns:m="{M}">'
        + entries
        + "</feed>"
    )

def parse_fixture():
    path = FIXTURES / "treasury_par_202611.xml"
    text = path.read_text(encoding="utf-8")
    return parse_treasury_xml(text)


class TestMonthsInRange(unittest.TestCase):
    def test_single_month(self):
        self.assertEqual(
            months_in_range("2026-11-15", "2026-11-20"),
            ["202611"],
        )

    def test_crosses_year_end(self):
        self.assertEqual(
            months_in_range("2026-12-20", "2027-01-05"),
            ["202612", "202701"]
        )

    def test_three_months(self):
        self.assertEqual(
            months_in_range("2026-10-15", "2026-12-15"),
            ["202610", "202611", "202612"]
        )


class TestSourceDataError(unittest.TestCase):
    def test_carries_type_and_message(self):
        e = SourceDataError(
            "parse_failed", "Blank value."
        )
        self.assertEqual(e.error_type, "parse_failed")
        self.assertEqual(str(e), "Blank value.")
        self.assertIsNone(e.status)

    def test_is_an_exception(self):
        with self.assertRaises(SourceDataError):
            raise SourceDataError(
                "fetch_failed", "HTTP status 500."
            )


class TestTenorName(unittest.TestCase):
    def test_whole_month(self):
        self.assertEqual(tenor_name("BC_1MONTH"), "1m")

    def test_fractional_month(self):
        self.assertEqual(tenor_name("BC_1_5MONTH"), "1.5m")

    def test_year(self):
        self.assertEqual(tenor_name("BC_30YEAR"), "30y")

    def test_display_duplicate_is_not_a_tenor(self):
        self.assertIsNone(tenor_name("BC_30YEARDISPLAY"))

    def test_non_tenor_field(self):
        self.assertIsNone(tenor_name("NEW_DATE"))


class TestParseTreasuryXmlFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = parse_fixture()
        cls.rows = result["observations"]
        cls.skipped = result["skipped_fields"]

    def test_november_2026_known_answers(self):
        dates = {row["date"] for row in self.rows}
        self.assertEqual(len(dates), 19)
        self.assertEqual(len(self.rows), 266)
        ten_year = [
            row for row in self.rows
            if row["date"] == "2026-11-02"
            and row["tenor"] == "10y"
        ]
        self.assertEqual(ten_year, [{
            "tenor": "10y",
            "field": "BC_10YEAR",
            "date": "2026-11-02",
            "value": "4.91",
            "unit": "percent",
        }])

    def test_no_skipped_fields(self):
        self.assertEqual(self.skipped, [])

    def test_first_and_last_dates(self):
        self.assertEqual(self.rows[0]["date"], "2026-11-02")
        self.assertEqual(self.rows[-1]["date"], "2026-11-30")


class TestParseTreasuryXmlSynthetic(unittest.TestCase):
    def test_unknown_bc_field_is_reported(self):
        xml = make_feed(
            DAY
            + "<d:BC_10YEAR>4.91</d:BC_10YEAR>"
            + "<d:BC_FOO>1.00</d:BC_FOO>"
            + "<d:BOGUS>1.00</d:BOGUS>"
        )
        result = parse_treasury_xml(xml)
        self.assertEqual(result["skipped_fields"], ["BC_FOO"])
        self.assertEqual(len(result["observations"]), 1)

    def test_malformed_xml_raises(self):
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml("<feed><entry>")
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_blank_value_raises(self):
        xml = make_feed(DAY + "<d:BC_10YEAR></d:BC_10YEAR>")
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml(xml)
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_non_numeric_value_raises(self):
        xml = make_feed(DAY + "<d:BC_10YEAR>N/A</d:BC_10YEAR>")
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml(xml)
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_missing_date_raises(self):
        xml = make_feed("<d:BC_10YEAR>4.91</d:BC_10YEAR>")
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml(xml)
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_unreadable_date_raises(self):
        xml = make_feed(
            "<d:NEW_DATE>tomorrow</d:NEW_DATE>"
            + "<d:BC_10YEAR>4.91</d:BC_10YEAR>"
        )
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml(xml)
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_empty_date_raises(self):
        xml = make_feed(
            "<d:NEW_DATE></d:NEW_DATE>"
            + "<d:BC_10YEAR>4.91</d:BC_10YEAR>"
        )
        with self.assertRaises(SourceDataError) as ctx:
            parse_treasury_xml(xml)
        self.assertEqual(ctx.exception.error_type, "parse_failed")


class TestCheckDatesInMonth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = parse_fixture()["observations"]

    def test_wrong_month_raises(self):
        with self.assertRaises(SourceDataError) as ctx:
            check_dates_in_month(self.rows, "202610")
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_right_month_passes(self):
        self.assertIsNone(check_dates_in_month(self.rows, "202611"))

    def test_stray_row_at_end_raises(self):
        rows = [{"date": "2026-11-02"}, {"date": "1990-01-02"}]
        with self.assertRaises(SourceDataError) as ctx:
            check_dates_in_month(rows, "202611")
        self.assertIn("1990-01-02", str(ctx.exception))
        self.assertIn("202611", str(ctx.exception))

    def test_same_month_wrong_year_raises(self):
        rows = [{"date": "2025-11-03"}]
        with self.assertRaises(SourceDataError):
            check_dates_in_month(rows, "202611")

    def test_empty_month_passes(self):
        """Decision record: no rows is not this check's error."""
        self.assertIsNone(check_dates_in_month([], "202611"))


class TestValidateTreasuryDates(unittest.TestCase):
    def assert_invalid(self, *args):
        with self.assertRaises(SourceDataError) as ctx:
            validate_treasury_inputs(*args)
        self.assertEqual(ctx.exception.error_type, "invalid_input")

    def test_valid_dates_pass(self):
        self.assertIsNone(
            validate_treasury_inputs("2026-11-01", "2026-11-30")
        )

    def test_single_day_passes(self):
        self.assertIsNone(
            validate_treasury_inputs("2026-11-02", "2026-11-02")
        )

    def test_non_string_date(self):
        self.assert_invalid(20261101, "2026-11-30")

    def test_slash_format(self):
        self.assert_invalid("01/11/2026", "2026-11-30")

    def test_compact_format(self):
        self.assert_invalid("20261101", "2026-11-30")

    def test_impossible_date(self):
        self.assert_invalid("2026-02-30", "2026-03-31")

    def test_bad_end_date(self):
        self.assert_invalid("2026-11-01", "30/11/2026")

    def test_start_after_end(self):
        self.assert_invalid("2026-11-30", "2026-11-01")

    def test_range_at_cap_passes(self):
        self.assertIsNone(
            validate_treasury_inputs("2026-01-01", "2027-01-02")
        )

    def test_range_over_cap(self):
        self.assert_invalid("2026-01-01", "2027-01-03")


class TestValidateTreasuryTenors(unittest.TestCase):
    START, END = "2026-11-01", "2026-11-30"

    def invalid_message(self, tenors):
        with self.assertRaises(SourceDataError) as ctx:
            validate_treasury_inputs(self.START, self.END, tenors)
        self.assertEqual(ctx.exception.error_type, "invalid_input")
        return str(ctx.exception)

    def test_valid_tenors_pass(self):
        self.assertIsNone(validate_treasury_inputs(
            self.START, self.END, ["1m", "1.5m", "10y"]
        ))

    def test_string_not_list(self):
        self.assertIn("list", self.invalid_message("10y"))

    def test_empty_list(self):
        self.invalid_message([])

    def test_non_string_tenor(self):
        self.invalid_message([10])

    def test_uppercase_rejected(self):
        self.invalid_message(["10Y"])

    def test_field_name_rejected(self):
        self.assertIn("10y", self.invalid_message(["BC_10YEAR"]))

    def test_duplicate_named(self):
        msg = self.invalid_message(["10y", "2y", "10y"])
        self.assertIn("10y", msg)
        self.assertNotIn("2y", msg)


class TestFetchTreasuryXml(unittest.TestCase):
    def test_url_matches_fixture_request(self):
        self.assertEqual(build_treasury_url("202611"), NOV_URL)

    @mock.patch("treasury_tool.httpx2.get")
    def test_non_200_is_fetch_failed(self, get):
        get.return_value = SimpleNamespace(
            status_code=404, text="<!doctype html>"
        )
        with self.assertRaises(SourceDataError) as ctx:
            fetch_treasury_xml("202701")
        self.assertEqual(ctx.exception.error_type, "fetch_failed")
        self.assertIn("404", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 404)

    @mock.patch("treasury_tool.httpx2.get")
    def test_request_error_is_fetch_failed(self, get):
        get.side_effect = httpx2.ConnectError("refused")
        with self.assertRaises(SourceDataError) as ctx:
            fetch_treasury_xml("202611")
        self.assertEqual(ctx.exception.error_type, "fetch_failed")
        self.assertIsNone(ctx.exception.status)

    @mock.patch("treasury_tool.httpx2.get")
    def test_html_body_is_parse_failed(self, get):
        get.return_value = SimpleNamespace(
            status_code=200, text="<!doctype html><html>"
        )
        with self.assertRaises(SourceDataError) as ctx:
            fetch_treasury_xml("202611")
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    @mock.patch("treasury_tool.httpx2.get")
    def test_success_returns_text(self, get):
        path = FIXTURES / "treasury_par_202611.xml"
        text = path.read_text(encoding="utf-8")
        get.return_value = SimpleNamespace(status_code=200, text=text)
        self.assertEqual(fetch_treasury_xml("202611"), text)
        get.assert_called_once_with(
            NOV_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )


class TestTreasuryToday(unittest.TestCase):
    def test_still_previous_day_in_new_york(self):
        now = datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc)
        self.assertEqual(treasury_today(now), date(2026, 12, 31))

    def test_same_day_in_new_york(self):
        now = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
        self.assertEqual(treasury_today(now), date(2027, 1, 1))


class TestSplitFutureMonths(unittest.TestCase):
    TODAY = date(2026, 12, 18)

    def test_past_months_fetched(self):
        self.assertEqual(
            split_future_months(["202610", "202611"], self.TODAY),
            (["202610", "202611"], []),
        )

    def test_current_month_fetched(self):
        self.assertEqual(
            split_future_months(["202612"], self.TODAY),
            (["202612"], []),
        )

    def test_range_into_future(self):
        self.assertEqual(
            split_future_months(["202612", "202701"], self.TODAY),
            (["202612"], ["202701"]),
        )

    def test_all_future(self):
        self.assertEqual(
            split_future_months(["202702"], self.TODAY),
            ([], ["202702"]),
        )

    def test_across_year_end(self):
        self.assertEqual(
            split_future_months(["202612", "202701"], date(2027, 1, 5)),
            (["202612", "202701"], []),
        )

    def test_across_year_end(self):
        self.assertEqual(
            split_future_months(["202612", "202701"], date(2027, 1, 5)),
            (["202612", "202701"], []),
        )

    def test_single_digit_month_today(self):
        self.assertEqual(
            split_future_months(["202701", "202702"], date(2027, 1, 5)),
            (["202701"], ["202702"]),
        )


NOW = datetime(2026, 12, 17, 19, 0, tzinfo=timezone.utc)


def fixture_text():
    path = FIXTURES / "treasury_par_202611.xml"
    return path.read_text(encoding="utf-8")


class TestParCurve(unittest.TestCase):
    def run_tool(self, start, end, tenors=None, feeds=None, now=NOW):
        if feeds is None:
            feeds = {"202611": fixture_text()}
        with mock.patch(
            "treasury_tool.fetch_treasury_xml",
            side_effect=feeds.__getitem__,
        ) as fetch:
            result = _par_curve(start, end, tenors, now)
        return result, fetch

    def test_single_day_selected_tenors(self):
        result, fetch = self.run_tool(
            "2026-11-02", "2026-11-02", ["10y", "5y", "1.5m"]
        )
        rows = result["observations"]
        self.assertTrue(result["ok"])
        self.assertEqual(
            [r["tenor"] for r in rows], ["1.5m", "5y", "10y"]
        )
        self.assertEqual(
            [r["value"] for r in rows], ["4.09", "4.70", "4.91"]
        )
        self.assertEqual(result["source_urls"], [NOV_URL])
        fetch.assert_called_once_with("202611")

    def test_whole_month_all_tenors(self):
        result, _ = self.run_tool("2026-11-01", "2026-11-30")
        rows = result["observations"]
        self.assertEqual(len(rows), 266)
        self.assertEqual(rows[0]["date"], "2026-11-02")
        self.assertEqual(rows[-1]["date"], "2026-11-30")
        self.assertEqual(result["skipped_fields"], [])
        self.assertEqual(result["notes"], [])
        self.assertEqual(
            result["retrieved_at"], "2026-12-17T19:00:00+00:00"
        )

    def test_range_skips_holiday(self):
        result, _ = self.run_tool("2026-11-10", "2026-11-12")
        rows = result["observations"]
        self.assertEqual(len(rows), 28)
        self.assertEqual(
            {r["date"] for r in rows}, {"2026-11-10", "2026-11-12"}
        )

    def test_holiday_only_is_empty_with_note(self):
        result, _ = self.run_tool("2026-11-11", "2026-11-11")
        self.assertTrue(result["ok"])
        self.assertEqual(result["observations"], [])
        self.assertEqual(len(result["notes"]), 1)
        self.assertIn("No observations", result["notes"][0])
        self.assertEqual(result["source_urls"], [NOV_URL])

    def test_invalid_input_raises_before_fetch(self):
        with mock.patch("treasury_tool.fetch_treasury_xml") as fetch:
            with self.assertRaises(SourceDataError) as ctx:
                _par_curve("2026-11-30", "2026-11-01", None, NOW)
        self.assertEqual(ctx.exception.error_type, "invalid_input")
        fetch.assert_not_called()

    def test_wrong_month_feed_is_parse_failed(self):
        # The date filter would hide November rows in a December
        # request, so the month check must run before filtering.
        with self.assertRaises(SourceDataError) as ctx:
            self.run_tool(
                "2026-12-01", "2026-12-05",
                feeds={"202612": fixture_text()},
            )
        self.assertEqual(ctx.exception.error_type, "parse_failed")

    def test_missing_tenor_lists_available(self):
        with self.assertRaises(SourceDataError) as ctx:
            self.run_tool("2026-11-02", "2026-11-02", ["10y", "15y"])
        self.assertEqual(ctx.exception.error_type, "invalid_input")
        message = str(ctx.exception)
        self.assertIn("feed: 15y.", message)
        self.assertIn(
            "Available: 1m, 1.5m, 2m, 3m, 4m, 6m, 1y, 2y, 3y, "
            "5y, 7y, 10y, 20y, 30y.",
            message,
        )

    def test_tenor_checked_against_whole_month(self):
        # 11 Nov is a holiday: no rows in range, but 10y is in
        # the month's feed, so this is an empty result, not an error.
        result, _ = self.run_tool("2026-11-11", "2026-11-11", ["10y"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["observations"], [])

    def test_empty_feed_skips_tenor_check(self):
        result, _ = self.run_tool(
            "2026-11-02", "2026-11-02", ["10y"],
            feeds={"202611": make_feed()},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["observations"], [])

    def test_range_into_future_skips_month(self):
        # 30 Nov 2026, 15:00 in New York: December is in the future.
        now = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)
        result, fetch = self.run_tool(
            "2026-11-25", "2026-12-05", now=now
        )
        fetch.assert_called_once_with("202611")
        self.assertEqual(len(result["observations"]), 42)
        self.assertEqual(result["source_urls"], [NOV_URL])
        self.assertEqual(len(result["notes"]), 1)
        self.assertIn("2026-12", result["notes"][0])

    def test_range_wholly_in_future(self):
        result, fetch = self.run_tool(
            "2027-01-01", "2027-01-31", ["10y"]
        )
        fetch.assert_not_called()
        self.assertTrue(result["ok"])
        self.assertEqual(result["observations"], [])
        self.assertEqual(result["source_urls"], [])
        self.assertEqual(len(result["notes"]), 1)
        self.assertIn("2027-01", result["notes"][0])
        self.assertNotIn("No observations", result["notes"][0])

    def test_today_is_new_york_date(self):
        # 03:00 UTC on 1 Dec is 22:00 on 30 Nov in New York, so
        # December is still in the future and is not fetched.
        now = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)
        result, fetch = self.run_tool(
            "2026-11-25", "2026-12-05", now=now
        )
        fetch.assert_called_once_with("202611")
        self.assertIn("2026-12", result["notes"][0])

    def test_two_months_fetched_in_order(self):
        # 29 Oct is outside the range; 30 Oct and 2 Nov are inside.
        october = make_feed(
            "<d:NEW_DATE>2026-10-29T00:00:00</d:NEW_DATE>"
            "<d:BC_10YEAR>4.75</d:BC_10YEAR>",
            "<d:NEW_DATE>2026-10-30T00:00:00</d:NEW_DATE>"
            "<d:BC_10YEAR>4.80</d:BC_10YEAR>",
        )
        result, fetch = self.run_tool(
            "2026-10-30", "2026-11-02",
            feeds={"202610": october, "202611": fixture_text()},
        )
        self.assertEqual(
            fetch.call_args_list,
            [mock.call("202610"), mock.call("202611")],
        )
        self.assertEqual(
            result["source_urls"],
            [NOV_URL.replace("202611", "202610"), NOV_URL],
        )
        rows = result["observations"]
        self.assertEqual(len(rows), 15)
        self.assertEqual(
            (rows[0]["date"], rows[0]["value"]), ("2026-10-30", "4.80")
        )
        self.assertEqual(rows[-1]["date"], "2026-11-02")

    def test_skipped_fields_merged_across_months(self):
        october = make_feed(
            "<d:NEW_DATE>2026-10-30T00:00:00</d:NEW_DATE>"
            "<d:BC_10YEAR>4.80</d:BC_10YEAR><d:BC_ZED>1</d:BC_ZED>"
        )
        november = make_feed(
            "<d:NEW_DATE>2026-11-02T00:00:00</d:NEW_DATE>"
            "<d:BC_10YEAR>4.91</d:BC_10YEAR><d:BC_AAA>1</d:BC_AAA>"
        )
        result, _ = self.run_tool(
            "2026-10-30", "2026-11-02",
            feeds={"202610": october, "202611": november},
        )
        self.assertEqual(result["skipped_fields"], ["BC_AAA", "BC_ZED"])


class TestGetTreasuryParCurve(unittest.TestCase):
    def call(self, *args, **patch_kwargs):
        with mock.patch(
            "treasury_tool.fetch_treasury_xml", **patch_kwargs
        ) as fetch:
            result = get_treasury_par_curve(*args)
        return result, fetch

    def test_invalid_input_becomes_error_dict(self):
        result, fetch = self.call("2026-11-30", "2026-11-01")
        self.assertEqual(
            set(result), {"ok", "error_type", "message"}
        )
        self.assertIs(result["ok"], False)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("after end_date", result["message"])
        fetch.assert_not_called()

    def test_fetch_error_passed_through(self):
        error = SourceDataError(
            "fetch_failed", "Treasury returned HTTP 503 for month 202611."
        )
        result, _ = self.call(
            "2026-11-02", "2026-11-02", side_effect=error
        )
        self.assertEqual(result, {
            "ok": False,
            "error_type": "fetch_failed",
            "message": "Treasury returned HTTP 503 for month 202611.",
        })

    def test_success_uses_real_clock(self):
        result, _ = self.call(
            "2026-11-02", "2026-11-02", return_value=fixture_text()
        )
        self.assertIs(result["ok"], True)
        self.assertEqual(len(result["observations"]), 14)
        retrieved = datetime.fromisoformat(result["retrieved_at"])
        self.assertEqual(retrieved.utcoffset().total_seconds(), 0)

    def test_unexpected_exception_is_not_swallowed(self):
        # A bug must surface as a bug, not as a data error.
        with self.assertRaises(RuntimeError):
            self.call(
                "2026-11-02", "2026-11-02",
                side_effect=RuntimeError("bug"),
            )
