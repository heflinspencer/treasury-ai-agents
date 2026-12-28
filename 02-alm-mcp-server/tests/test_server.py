"""The server as a client sees it: tool list, results and errors."""

import contextlib
import io
import json
import logging
import sys
import unittest
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

import alm_server

SERVER_FILE = Path(alm_server.__file__).resolve()


def setUpModule():
    logging.disable(logging.WARNING)  # expected refusals clutter the output


def tearDownModule():
    logging.disable(logging.NOTSET)


def body(result):
    return json.loads(result.content[0].text)


class TestServer(unittest.IsolatedAsyncioTestCase):
    async def test_lists_one_read_only_tool(self):
        async with Client(alm_server.mcp) as client:
            tools = (await client.list_tools()).tools
        self.assertEqual([t.name for t in tools], ["run_eve_scenarios"])
        self.assertTrue(tools[0].annotations.read_only_hint)
        self.assertEqual(tools[0].input_schema["required"], ["balance_sheet"])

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


class TestStdout(unittest.TestCase):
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
