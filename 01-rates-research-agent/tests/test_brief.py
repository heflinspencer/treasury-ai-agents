import inspect
import unittest

from brief import TOOL_FUNCTIONS, TOOLS, dispatch
from boe_tool import SERIES_CODES, get_boe_series
from calc_tool import difference_bp
from treasury_tool import get_treasury_par_curve


def fake_tool(start_date, end_date, tenors=None):
    fake_tool.calls.append((start_date, end_date, tenors))
    return {"ok": True, "observations": []}


def failing_tool(start_date):
    return {"ok": False, "error_type": "fetch_failed", "message": "Down."}


def buggy_tool(start_date):
    raise RuntimeError("bug")


FAKES = {
    "fake_tool": fake_tool,
    "failing_tool": failing_tool,
    "buggy_tool": buggy_tool,
}


class TestDispatch(unittest.TestCase):
    def setUp(self):
        fake_tool.calls = []

    def test_valid_call_runs_tool(self):
        result, is_error = dispatch(
            "fake_tool",
            {"start_date": "2026-12-14", "end_date": "2026-12-18"},
            FAKES,
        )
        self.assertEqual(result, {"ok": True, "observations": []})
        self.assertIs(is_error, False)
        self.assertEqual(
            fake_tool.calls, [("2026-12-14", "2026-12-18", None)]
        )

    def test_ok_false_is_error(self):
        result, is_error = dispatch(
            "failing_tool", {"start_date": "2026-12-14"}, FAKES
        )
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "fetch_failed")

    def test_unknown_tool(self):
        result, is_error = dispatch("get_libor", {}, FAKES)
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("get_libor", result["message"])
        self.assertIn("buggy_tool, failing_tool, fake_tool",
                      result["message"])

    def test_unknown_argument_not_called(self):
        result, is_error = dispatch(
            "fake_tool",
            {"start_date": "2026-12-14", "end_date": "2026-12-18",
             "series": ["sonia"], "_now": "x"},
            FAKES,
        )
        self.assertIs(is_error, True)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("_now, series", result["message"])
        self.assertEqual(fake_tool.calls, [])

    def test_missing_argument_not_called(self):
        result, is_error = dispatch(
            "fake_tool", {"start_date": "2026-12-14"}, FAKES
        )
        self.assertIs(is_error, True)
        self.assertIn("end_date", result["message"])
        self.assertNotIn("tenors", result["message"])
        self.assertEqual(fake_tool.calls, [])

    def test_tool_exception_propagates(self):
        with self.assertRaises(RuntimeError):
            dispatch("buggy_tool", {"start_date": "2026-12-14"}, FAKES)

    def test_registry_has_both_tools(self):
        self.assertEqual(TOOL_FUNCTIONS, {
            "get_boe_series": get_boe_series,
            "get_treasury_par_curve": get_treasury_par_curve,
            "difference_bp": difference_bp,
        })


class TestToolSchemas(unittest.TestCase):
    def test_names_match_functions(self):
        self.assertEqual(
            [t["name"] for t in TOOLS], list(TOOL_FUNCTIONS)
        )

    def test_properties_match_signatures(self):
        for tool in TOOLS:
            with self.subTest(tool=tool["name"]):
                params = inspect.signature(
                    TOOL_FUNCTIONS[tool["name"]]
                ).parameters
                schema = tool["input_schema"]
                self.assertEqual(
                    set(schema["properties"]), set(params)
                )
                required = {
                    p for p, spec in params.items()
                    if spec.default is inspect.Parameter.empty
                }
                self.assertEqual(set(schema["required"]), required)

    def test_boe_series_enum_matches_tool(self):
        boe = next(t for t in TOOLS if t["name"] == "get_boe_series")
        enum = boe["input_schema"]["properties"]["series"]["items"]["enum"]
        self.assertEqual(set(enum), set(SERIES_CODES))

    def test_every_tool_has_a_description(self):
        for tool in TOOLS:
            with self.subTest(tool=tool["name"]):
                self.assertGreater(len(tool["description"]), 50)
