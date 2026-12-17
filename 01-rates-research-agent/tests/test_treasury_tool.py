import unittest
from pathlib import Path

from treasury_tool import (
    SourceDataError,
    parse_treasury_xml,
    tenor_name,
    months_in_range,
)

FIXTURES = Path(__file__).parent / "fixtures"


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
        path = FIXTURES / "treasury_par_202611.xml"
        text = path.read_text(encoding="utf-8")
        result = parse_treasury_xml(text)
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
