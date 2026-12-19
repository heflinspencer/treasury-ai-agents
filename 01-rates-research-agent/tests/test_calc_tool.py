import unittest

from calc_tool import difference_bp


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
