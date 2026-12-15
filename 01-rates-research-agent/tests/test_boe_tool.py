import unittest

from boe_tool import validate_boe_inputs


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

    

if __name__ == "__main__":
    unittest.main()
