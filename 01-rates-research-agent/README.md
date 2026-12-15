# Rates Research Agent (In Progress)

The goal is an agent that pulls public interest rate data through tools I write and drafts a weekly rates brief, with every figure traced to its source.

**It is not an agent yet.** So far there is one data tool, for the Bank of England, and its tests. No LLM is involved at this stage.

## Status

| Piece | Status |
|---|---|
| Bank of England tool (`boe_tool.py`) | Done |
| Tests for the Bank of England tool | 37 offline unit tests passing; the HTTP fetch is not unit tested |
| US Treasury tool | Not started |
| Claude calling the tools | Not started |
| Evaluation set with known answers | Not started |

## What It Does

`get_boe_series` fetches daily Bank Rate and SONIA from the Bank of England's Interactive Database for a date range.

```python
from boe_tool import get_boe_series

result = get_boe_series(
    ["bank_rate", "sonia"], "2026-12-01", "2026-12-11"
)
```

A successful call returns a dictionary with:

- `ok` = `True`
- `source` and `source_url` = where the data came from, including the exact URL fetched
- `retrieved_at` = when it was fetched (UTC)
- `observations` = one row per series per day, for example:

```python
{"series": "sonia", "date": "2026-12-03",
 "value": "3.9860", "value_raw": "3.986",
 "unit": "percent",
 "last_updated": "2026-12-07 09:30:00"}
```

- `latest_available` = the most recent observation date the Bank has for each series
- `notes` = attribution, plus a note for any series with no observations in the range

## Design Choices

- **Series names come from a fixed list** (`bank_rate`, `sonia`), so a caller cannot invent a series code.
- **Values are strings, not floats.** Values are reproduced as returned by the source, with trailing zeros restored to the Bank's stated precision (4 decimal places), and the raw value kept alongside in `value_raw`. Padding may add zeros but never changes a digit: a value with more places than expected is returned exactly as sent.
- **Errors are returned as data**, not raised: `ok` is `False`, with an `error_type` of `invalid_input`, `fetch_failed` or `parse_failed`, and a message.
- **An empty range is not an error.** A weekend-only range returns `ok: True`, no observations, and a note giving the latest available date.
- **The date range is capped** at a 366-day difference between start and end.

## How To Run The Tests

Requires Python 3.10 or newer. Set up the environment as described in `00-first-call/README.md`, then:

```bash
cd 01-rates-research-agent
python -m unittest -v
```

The tests need no API key and no network. They read two saved Bank of England responses in `tests/fixtures/`.

## Tests

| Function | Tests | Method |
|---|---|---|
| `validate_boe_inputs` | 8 | Called directly |
| `_pad` | 7 | Called directly, including the no-rounding guard |
| `build_boe_url`, `_boe_date` | 4 | Called directly |
| `parse_boe_xml` | 13 | Two real saved responses, plus hand-written XML for error cases |
| `get_boe_series` | 5 | The network fetch is replaced with a stand-in |
| `fetch_boe_xml` | 0 | Not unit tested |

The tests found one defect, now fixed: a date that was not a string crashed the tool instead of returning `invalid_input`.

## Limitations

1. There is no agent and no LLM yet. This folder currently holds one data tool.
2. The function that makes the HTTP request has no unit tests, and there is no live test. If the Bank changed its response format or blocked the request, nothing automated would notice.
3. The `get_boe_series` tests replace the fetch with a stand-in, so they prove how the tool handles a response, not that the request itself works.
4. Only two series are supported, and only from one source.
5. The 4-decimal precision is my assertion, based on the Bank's series notes. The feed itself drops trailing zeros.
6. A fixed weekly brief does not strictly need an agent; a script plus one API call would do. The tool loop is justified for ad-hoc questions, and as a learning exercise.

## Data and Attribution

Contains public sector information licensed under the Open Government Licence v3.0.
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and copyright the Governor and Company of the Bank of England. The trade marks “Bank of England” and “SONIA” are registered trade marks of the Bank of England.

Details of the saved test responses are in `tests/fixtures/README.md`.
