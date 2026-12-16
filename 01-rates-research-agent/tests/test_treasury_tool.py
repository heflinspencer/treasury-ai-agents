import unittest

from treasury_tool import (
    SourceDataError,
    months_in_range,
)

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

    def test_is_an_exception(self):
        with self.assertRaises(SourceDataError):
            raise SourceDataError(
                "fetch_failed", "HTTP status 500."
            )