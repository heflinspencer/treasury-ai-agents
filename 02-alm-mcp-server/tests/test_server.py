"""The server as a client sees it: tool list, results and errors."""

import contextlib
import io
import json
import logging
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

import alm_server
import rates_source
from tests.test_rates_source import NOVEMBER, failing, feed

SERVER_FILE = Path(alm_server.__file__).resolve()


def setUpModule():
    logging.disable(logging.WARNING)  # expected refusals clutter the output


def tearDownModule():
    logging.disable(logging.NOTSET)


def body(result):
    return json.loads(result.content[0].text)


class TestServer(unittest.IsolatedAsyncioTestCase):
    async def test_lists_its_read_only_tools(self):
        # Every input is required: the SDK drops a misspelt argument
        # silently, so a default would be used without anyone noticing
        async with Client(alm_server.mcp) as client:
            tools = (await client.list_tools()).tools
        self.assertEqual(
            {t.name: t.input_schema["required"] for t in tools},
            {"run_eve_scenarios": ["balance_sheet"],
             "get_zero_curve": ["curve_date"]},
        )
        for tool in tools:
            with self.subTest(tool=tool.name):
                self.assertTrue(tool.annotations.read_only_hint)

    async def test_reports_eve_as_text_to_two_decimals(self):
        async with Client(alm_server.mcp) as client:
            result = await client.call_tool(
                "run_eve_scenarios", {"balance_sheet": "demo_usd"}
            )
        self.assertFalse(result.is_error)
        data = body(result)
        self.assertIs(data["ok"], True)
        self.assertEqual(data["balance_sheet"], "demo_usd")
        self.assertEqual(data["unit"], "USD millions")
        self.assertEqual(data["base_eve"], "10.00")
        self.assertEqual(
            [(s["scenario"], s["shift_bp"]) for s in data["scenarios"]],
            [("parallel_up", 200), ("parallel_down", -200)],
        )
        self.assertEqual(data["worst_scenario"], "parallel_up")
        # Hand-checked against the closed forms in test_eve.py
        self.assertEqual(data["scenarios"][0]["change_in_eve"], "-1.43")

    async def test_says_the_curve_is_not_market_data(self):
        async with Client(alm_server.mcp) as client:
            result = await client.call_tool(
                "run_eve_scenarios", {"balance_sheet": "demo_usd"}
            )
        self.assertIn("not market data", body(result)["curve"])

    async def test_says_loans_do_not_prepay(self):
        async with Client(alm_server.mcp) as client:
            result = await client.call_tool(
                "run_eve_scenarios", {"balance_sheet": "demo_usd"}
            )
        self.assertIn("Loans do not prepay.", body(result)["assumptions"])

    async def test_description_names_every_shock_it_runs(self):
        # So Claude knows what is available before it calls the tool
        async with Client(alm_server.mcp) as client:
            description = (await client.list_tools()).tools[0].description
        for shift_bp in alm_server.SHOCKS_USD.values():
            with self.subTest(shift_bp=shift_bp):
                self.assertIn(f"{shift_bp:+d}bp", description)

    async def test_unknown_balance_sheet_is_an_error(self):
        async with Client(alm_server.mcp) as client:
            result = await client.call_tool(
                "run_eve_scenarios", {"balance_sheet": "real_bank"}
            )
        self.assertTrue(result.is_error)
        self.assertIn("demo_usd", result.content[0].text)

    async def test_starts_over_stdio_from_another_folder(self):
        # As Claude Desktop does: its own process, not started in this folder
        params = StdioServerParameters(
            command=sys.executable, args=[str(SERVER_FILE)], cwd="/"
        )
        async with Client(stdio_client(params)) as client:
            result = await client.call_tool(
                "run_eve_scenarios", {"balance_sheet": "demo_usd"}
            )
        self.assertEqual(body(result)["base_eve"], "10.00")


class TestZeroCurve(unittest.IsolatedAsyncioTestCase):
    async def call(self, curve_date):
        async with Client(alm_server.mcp) as client:
            return await client.call_tool(
                "get_zero_curve", {"curve_date": curve_date}
            )

    async def test_reports_par_and_zero_rates_as_text(self):
        # Zeros agree with the separate calculation in test_curve.py
        with feed(m202611=NOVEMBER):
            result = await self.call("2026-11-30")
        self.assertFalse(result.is_error)
        data = body(result)
        self.assertEqual(data["curve_date"], "2026-11-30")
        self.assertEqual(data["unit"], "percent a year")
        self.assertEqual(
            [(r["tenor"], r["par_yield"], r["zero_rate"])
             for r in data["rates"]],
            [("1m", "4.28", "4.27"), ("1.5m", "4.29", "4.28"),
             ("2m", "4.31", "4.29"), ("3m", "4.32", "4.30"),
             ("4m", "4.40", "4.37"), ("6m", "4.50", "4.45"),
             ("1y", "4.64", "4.59"), ("2y", "4.74", "4.69"),
             ("3y", "4.74", "4.69"), ("5y", "4.76", "4.71"),
             ("7y", "4.83", "4.78"), ("10y", "4.93", "4.90"),
             ("20y", "5.35", "5.47"), ("30y", "5.31", "5.33")],
        )

    async def test_reports_forwards_between_published_tenors(self):
        with feed(m202611=NOVEMBER):
            data = body(await self.call("2026-11-30"))
        forwards = {f["forward"]: f for f in data["forwards"]}
        self.assertEqual(
            list(forwards),
            ["1y1y", "2y1y", "3y2y", "5y5y", "10y10y", "20y10y"],
        )
        # (10 x 4.899 - 5 x 4.707) / 5 = 5.09
        self.assertEqual(forwards["5y5y"]["rate"], "5.09")
        self.assertEqual(
            forwards["5y5y"]["meaning"], "5-year rate starting in 5 years"
        )

    async def test_leaves_out_a_forward_whose_tenor_is_not_published(self):
        # Treasury published no 30-year from 2002 to 2006
        no_30y = NOVEMBER.replace("BC_30YEAR", "BC_UNKNOWN")
        with feed(m202611=no_30y):
            data = body(await self.call("2026-11-30"))
        self.assertEqual(data["rates"][-1]["tenor"], "20y")
        self.assertEqual(data["forwards"][-1]["forward"], "10y10y")

    async def test_says_where_the_rates_came_from(self):
        with feed(m202611=NOVEMBER):
            data = body(await self.call("2026-11-30"))
        self.assertIn("US Treasury", data["source"])
        self.assertTrue(data["source_url"].endswith("=202611"))

    async def test_states_what_could_mislead_a_reader(self):
        with feed(m202611=NOVEMBER):
            data = body(await self.call("2026-11-30"))
        assumptions = " ".join(data["assumptions"])
        for phrase in ("continuously compounded", "not a forecast",
                       "2 decimals", "Beyond 10 years", "simple interest"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, assumptions)

    async def test_a_day_without_a_curve_is_an_error_not_another_day(self):
        with feed(m202611=NOVEMBER):
            result = await self.call("2026-11-28")
        self.assertTrue(result.is_error)
        self.assertIn("Saturday", result.content[0].text)
        self.assertIn("2026-11-27", result.content[0].text)

    async def test_treasury_unreachable_is_an_error_with_the_reason(self):
        down = [rates_source.SourceDataError("fetch_failed", "HTTP 503")] * 2
        with failing(*down):
            result = await self.call("2026-11-30")
        self.assertTrue(result.is_error)
        self.assertIn("unavailable", result.content[0].text)
        self.assertIn("HTTP 503", result.content[0].text)

    async def test_something_that_is_not_a_date_is_an_error(self):
        for value in ("30/11/2026", "2026-02-30", "latest"):
            with self.subTest(value=value), feed() as fetch:
                result = await self.call(value)
                self.assertTrue(result.is_error)
                self.assertIn("valid date", result.content[0].text)
                fetch.assert_not_called()

    async def test_today_is_the_date_in_new_york(self):
        # 03:00 UTC on 1 December is still 30 November in New York
        clock = mock.Mock(wraps=datetime)
        clock.now.return_value = datetime(2026, 12, 1, 3, tzinfo=timezone.utc)
        with mock.patch.object(alm_server, "datetime", clock), feed():
            result = await self.call("2026-12-01")
        self.assertTrue(result.is_error)
        self.assertIn("in the future", result.content[0].text)


class TestStdout(unittest.TestCase):
    def test_get_zero_curve_prints_nothing(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), feed(m202611=NOVEMBER):
            alm_server.get_zero_curve(date(2026, 11, 30))
        self.assertEqual(printed.getvalue(), "")

    def test_the_tool_prints_nothing(self):
        # Over stdio, stdout carries the protocol
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            alm_server.run_eve_scenarios("demo_usd")
        self.assertEqual(printed.getvalue(), "")


class TestMoney(unittest.TestCase):
    def test_two_decimals_and_no_negative_zero(self):
        for value, text in ((1.005, "1.00"), (-2.345678, "-2.35"),
                            (-0.001, "0.00"), (0.0, "0.00")):
            with self.subTest(value=value):
                self.assertEqual(alm_server.money(value), text)


if __name__ == "__main__":
    unittest.main()
