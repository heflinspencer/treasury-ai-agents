import unittest

from calc_tool import difference_bp, subtract_bp


class TestDifferenceBp(unittest.TestCase):
    def test_spread_is_exact(self):
        # In floats, (4.91 - 4.70) * 100 is 21.000000000000085.
        self.assertEqual(difference_bp("4.91", "4.70"), {
            "ok": True, "a": "4.91", "b": "4.70",
            "difference_bp": "21",
        })

    def test_negative_with_four_decimals(self):
        # SONIA 4 Nov minus SONIA 5 Nov (known answers in the doc).
        result = difference_bp("3.7335", "3.9824")
        self.assertEqual(result["difference_bp"], "-24.89")

    def test_more_places_than_a_float_shows(self):
        # f"{float:f}" rounds to 6 places: 12.345679.
        self.assertEqual(
            difference_bp("0.123456789", "0")["difference_bp"],
            "12.3456789",
        )

    def test_whole_numbers_keep_their_zeros(self):
        # Stripping zeros from "100" without a "." would give "1".
        self.assertEqual(
            difference_bp("5", "4")["difference_bp"], "100"
        )

    def test_zero(self):
        self.assertEqual(
            difference_bp("4.70", "4.70")["difference_bp"], "0"
        )

    def test_order_is_a_minus_b(self):
        self.assertEqual(
            difference_bp("4.70", "4.91")["difference_bp"], "-21"
        )

    def test_rejects_non_string(self):
        result = difference_bp(4.91, "4.70")
        self.assertEqual(result["ok"], False)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("a must be", result["message"])

    def test_rejects_nan_and_percent(self):
        for bad in ("NaN", "4.9%", "1e2", ""):
            with self.subTest(bad=bad):
                result = difference_bp("4.91", bad)
                self.assertEqual(result["error_type"], "invalid_input")
                self.assertIn("b must be", result["message"])


class TestSubtractBp(unittest.TestCase):
    def test_change_in_spread(self):
        # 2s10s of 21 bp now against 18 bp a week earlier.
        self.assertEqual(subtract_bp("21", "18"), {
            "ok": True, "a": "21", "b": "18", "difference_bp": "3",
        })

    def test_not_scaled_by_100(self):
        self.assertEqual(
            subtract_bp("0.5", "0.25")["difference_bp"], "0.25"
        )

    def test_negative_inputs(self):
        self.assertEqual(
            subtract_bp("-26.65", "-30")["difference_bp"], "3.35"
        )

    def test_trailing_zeros_stripped(self):
        self.assertEqual(
            subtract_bp("10.50", "0.50")["difference_bp"], "10"
        )

    def test_order_is_a_minus_b(self):
        self.assertEqual(subtract_bp("18", "21")["difference_bp"], "-3")

    def test_rejects_non_string(self):
        result = subtract_bp(21, "18")
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("a must be", result["message"])
        self.assertIn("'21'", result["message"])

    def test_rejects_units_in_string(self):
        result = subtract_bp("21", "18bp")
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("b must be", result["message"])
