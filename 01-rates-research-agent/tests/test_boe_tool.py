import unittest
from decimal import InvalidOperation

from boe_tool import (
    _boe_date,
    _pad,
    build_boe_url,
    validate_boe_inputs)


class TestValidation(unittest.TestCase):
    def test_unknown_series(self):
        result = validate_boe_inputs(
            ["libor"], "2026-12-01", "2026-12-11"
        )
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("libor", result["message"])
        self.assertIn("bank_rate", result["message"])

    
    def test_empty_series(self):
        result = validate_boe_inputs(
            [], "2026-12-01", "2026-12-11"
        )
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("empty", result["message"])

    
    def test_bad_date_format(self):
        result = validate_boe_inputs(
            ["sonia"], "01/11/2026", "2026-12-11"
        )
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("YYYY-MM-DD", result["message"])

    
    def test_start_after_end(self):
        result = validate_boe_inputs(
            ["sonia"], "2026-12-11", "2026-12-01"
        )
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("after", result["message"])

    
    def test_range_over_cap(self):
        result = validate_boe_inputs(
            ["sonia"], "2026-01-01", "2027-01-03"
        )
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("366", result["message"])

    
    def test_range_at_cap(self):
        result = validate_boe_inputs(
            ["sonia"], "2026-01-01", "2027-01-02"
        )
        self.assertIsNone(result)

    
    def test_valid_input(self):
        result = validate_boe_inputs(
            ["bank_rate", "sonia"], "2026-12-01", "2026-12-11"
        )
        self.assertIsNone(result)

    
    def test_non_string_date(self):
        result = validate_boe_inputs(
            ["sonia"], None, "2026-12-11"
        )
        self.assertEqual(result["error_type"], "invalid_input")


class TestPad(unittest.TestCase):
    def test_pads_integer(self):
        self.assertEqual(_pad("4", 4), "4.0000")

    def test_pads_three_places(self):
        self.assertEqual(_pad("3.986", 4), "3.9860")

    def test_full_precision_unchanged(self):
        self.assertEqual(_pad("3.7335", 4), "3.7335")

    def test_extra_places_returned_raw(self):
        self.assertEqual(_pad("3.98765", 4), "3.98765")

    def test_no_rounding_up(self):
        self.assertEqual(_pad("3.99995", 4), "3.99995")

    def test_blank_raises(self):
        with self.assertRaises(InvalidOperation):
            _pad("", 4)

    def test_none_raises(self):
        with self.assertRaises(TypeError):
            _pad(None, 4)

class TestBuildUrl(unittest.TestCase):
    def test_full_url_matches_fixture_request(self):
        expected = (
            "https://www.bankofengland.co.uk/boeapps/"
            "database/_iadb-fromshowcolumns.asp"
            "?CodeVer=new&xml.x=yes"
            "&Datefrom=01/Dec/2026&Dateto=11/Dec/2026"
            "&SeriesCodes=IUDBEDR,IUDSOIA"
        )
        url = build_boe_url(
            ["bank_rate", "sonia"], "2026-12-01", "2026-12-11"
        )
        self.assertEqual(url, expected)

    def test_single_series(self):
        url = build_boe_url(
            ["sonia"], "2026-12-01", "2026-12-11"
        )
        self.assertTrue(url.endswith("SeriesCodes=IUDSOIA"))

    def test_boe_date_pads_day(self):
        self.assertEqual(_boe_date("2026-01-05"), "05/Jan/2026")

    def test_boe_date_december(self):
        self.assertEqual(_boe_date("2026-12-31"), "31/Dec/2026")
    

if __name__ == "__main__":
    unittest.main()
