"""One day's Treasury par curve, from a saved response: no network."""

import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import rates_source
from rates_source import SourceDataError, par_curve_on, tenor_years

# Real response for November 2026, saved for Project 1. It has no rows for
# weekends, 11 November (Veterans Day) or 26 November (Thanksgiving).
NOVEMBER = (
    Path(__file__).resolve().parents[2]
    / "01-rates-research-agent/tests/fixtures/treasury_par_202611.xml"
).read_text(encoding="utf-8")
# Made up: the November response relabelled, ending on 30 October
OCTOBER = NOVEMBER.replace("2026-11-", "2026-10-")
EMPTY = "<feed></feed>"
TODAY = date(2026, 12, 27)


def http_error(status):
    return SourceDataError("fetch_failed", f"HTTP {status}", status=status)


def feed(**months):
    """Patch the fetch to return m202611=... for month 202611, and so on.

    An error given for a month is raised instead.
    """
    def fetch(month):
        outcome = months[f"m{month}"]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return mock.patch.object(
        rates_source, "fetch_treasury_xml", side_effect=fetch
    )


def failing(*outcomes):
    """Patch the fetch to give these outcomes in turn."""
    return mock.patch.object(
        rates_source, "fetch_treasury_xml", side_effect=outcomes
    )


class TestTenorYears(unittest.TestCase):
    def test_months_and_years(self):
        for name, years in (("1m", 1 / 12), ("1.5m", 0.125), ("6m", 0.5),
                            ("1y", 1.0), ("30y", 30.0)):
            with self.subTest(name=name):
                self.assertEqual(tenor_years(name), years)


class TestParCurveOn(unittest.TestCase):
    def test_returns_the_day_asked_for_exactly_as_published(self):
        # Read from the feed by eye; other days differ
        with feed(m202611=NOVEMBER):
            par = par_curve_on(date(2026, 11, 30), TODAY)
        self.assertEqual(par, {
            "1m": "4.28", "1.5m": "4.29", "2m": "4.31", "3m": "4.32",
            "4m": "4.40", "6m": "4.50", "1y": "4.64", "2y": "4.74",
            "3y": "4.74", "5y": "4.76", "7y": "4.83", "10y": "4.93",
            "20y": "5.35", "30y": "5.31",
        })

    def assert_no_curve(self, day, *phrases, today=TODAY, **months):
        with feed(**months), self.assertRaises(SourceDataError) as caught:
            par_curve_on(day, today)
        self.assertEqual(caught.exception.error_type, "no_data")
        for phrase in phrases:
            self.assertIn(phrase, str(caught.exception))
        return str(caught.exception)

    def test_weekend_names_the_friday_before(self):
        for day, name in ((28, "Saturday"), (29, "Sunday")):
            with self.subTest(name=name):
                self.assert_no_curve(
                    date(2026, 11, day), f"2026-11-{day}", name, "2026-11-27",
                    m202611=NOVEMBER,
                )

    def test_holiday_names_the_day_before_not_the_day_after(self):
        message = self.assert_no_curve(
            date(2026, 11, 26), "2026-11-26", "holiday", "2026-11-25",
            m202611=NOVEMBER,
        )
        self.assertNotIn("2026-11-27", message)

    def test_start_of_a_month_looks_in_the_month_before(self):
        self.assert_no_curve(
            date(2026, 11, 1), "2026-10-30",
            m202611=NOVEMBER, m202610=OCTOBER,
        )

    def test_start_of_a_year_looks_in_december(self):
        december = NOVEMBER.replace("2026-11-", "2025-12-")
        self.assert_no_curve(
            date(2026, 1, 1), "2025-12-30", m202601=EMPTY, m202512=december
        )

    def test_no_rows_in_either_month_names_no_date(self):
        self.assert_no_curve(
            date(1980, 6, 2), "no earlier curve", m198006=EMPTY, m198005=EMPTY
        )

    def test_404_for_the_current_month_means_nothing_published_yet(self):
        # Treasury answers 404, not an empty feed, for a month without data
        december = NOVEMBER.replace("2026-11-", "2026-12-")
        for day, reason in ((1, "not published yet"), (2, "Saturday")):
            with self.subTest(day=day):
                self.assert_no_curve(
                    date(2027, 1, day), reason, "2026-12-30",
                    today=date(2027, 1, day),
                    m202701=http_error(404), m202612=december,
                )

    def assert_unavailable(self, day, today, **months):
        with feed(**months), self.assertRaises(SourceDataError) as caught:
            par_curve_on(day, today)
        self.assertEqual(caught.exception.error_type, "fetch_failed")
        self.assertIn("unavailable", str(caught.exception))

    def test_404_for_an_older_month_is_still_an_error(self):
        # Otherwise a moved address would be reported as a holiday
        self.assert_unavailable(
            date(2026, 11, 30), TODAY,
            m202611=http_error(404), m202610=OCTOBER,
        )

    def test_404_for_every_month_is_still_an_error(self):
        # A moved address, met on the first day of a month
        today = date(2026, 12, 1)
        self.assert_unavailable(
            today, today, m202612=http_error(404), m202611=http_error(404)
        )

    def test_other_failures_in_the_current_month_are_still_errors(self):
        no_reply = SourceDataError("fetch_failed", "refused")
        for failure in (http_error(503), no_reply):
            with self.subTest(failure=str(failure)):
                self.assert_unavailable(
                    date(2026, 12, 1), date(2026, 12, 1),
                    m202612=failure, m202611=NOVEMBER,
                )

    def test_today_before_publication_says_not_published_yet(self):
        today = date(2026, 12, 1)
        self.assert_no_curve(
            today, "not published yet", "2026-11-30", today=today,
            m202612=EMPTY, m202611=NOVEMBER,
        )

    def test_future_date_is_refused_without_fetching(self):
        with feed() as fetch, self.assertRaises(SourceDataError) as caught:
            par_curve_on(date(2026, 12, 28), TODAY)
        self.assertEqual(caught.exception.error_type, "invalid_input")
        self.assertIn("2026-12-28 is in the future", str(caught.exception))
        self.assertIn("2026-12-27", str(caught.exception))
        fetch.assert_not_called()

    def test_wrong_month_in_the_response_is_refused(self):
        with feed(m202611=OCTOBER), self.assertRaises(SourceDataError) as caught:
            par_curve_on(date(2026, 11, 30), TODAY)
        self.assertEqual(caught.exception.error_type, "parse_failed")


class TestRetry(unittest.TestCase):
    def test_one_failure_is_tried_again(self):
        outcomes = [SourceDataError("fetch_failed", "HTTP 503"), NOVEMBER]
        with failing(*outcomes) as fetch:
            par = par_curve_on(date(2026, 11, 30), TODAY)
        self.assertEqual(par["10y"], "4.93")
        self.assertEqual(fetch.call_count, 2)

    def test_two_failures_say_unavailable_and_why(self):
        outcomes = [SourceDataError("fetch_failed", "HTTP 503")] * 3
        with failing(*outcomes) as fetch:
            with self.assertRaises(SourceDataError) as caught:
                par_curve_on(date(2026, 11, 30), TODAY)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(caught.exception.error_type, "fetch_failed")
        self.assertIn("unavailable", str(caught.exception))
        self.assertIn("HTTP 503", str(caught.exception))

    def test_an_unreadable_response_is_not_tried_again(self):
        # Asking again would not change the format
        outcomes = [SourceDataError("parse_failed", "not XML"), NOVEMBER]
        with failing(*outcomes) as fetch:
            with self.assertRaises(SourceDataError) as caught:
                par_curve_on(date(2026, 11, 30), TODAY)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(caught.exception.error_type, "parse_failed")


if __name__ == "__main__":
    unittest.main()
