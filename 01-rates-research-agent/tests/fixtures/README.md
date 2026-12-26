# Test fixtures

Saved responses from the Bank of England database (IADB)
and the US Treasury daily interest rate XML feed, used so
the tests never touch the network. The files are
unmodified: bytes exactly as received.

| File | Retrieved (UTC, approx.) | Request |
|---|---|---|
| boe_dec2026.xml | 2026-12-15 17:04 | Bank Rate and SONIA, 1 to 11 Dec 2026 |
| boe_empty_weekend.xml | 2026-12-15 17:08 | Bank Rate and SONIA, 5 to 6 Dec 2026 |
| treasury_par_202611.xml | 2026-12-16 15:47 | Daily par yield curve, November 2026 |

Source URLs:

- https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?CodeVer=new&xml.x=yes&Datefrom=01/Dec/2026&Dateto=11/Dec/2026&SeriesCodes=IUDBEDR,IUDSOIA
- https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?CodeVer=new&xml.x=yes&Datefrom=05/Dec/2026&Dateto=06/Dec/2026&SeriesCodes=IUDBEDR,IUDSOIA
- https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month=202611

## Bank of England: licence and attribution

Contains public sector information licensed under the
Open Government Licence v3.0.
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

SONIA and/or SONIA Compounded Index data licensed under the
Open Government Licence v3.0 and copyright the Governor and
Company of the Bank of England. The trade marks “Bank of
England” and “SONIA” are registered trade marks of the Bank
of England.

## US Treasury: source and terms

Source: U.S. Department of the Treasury, Daily Treasury
Par Yield Curve Rates.

No licence or attribution wording was found on the feed's
documentation page when checked on 15 December 2026:
https://home.treasury.gov/treasury-daily-interest-rate-xml-feed

## Recorded agent runs (`runs/`)

Live runs of `brief.py` for the week ending
18 December 2026, copied unmodified from `briefs/` (which
is git-ignored). Each run is a brief as delivered (`.md`,
with the Attribution section `main` appends) and its
transcript (`.transcript.json`). Used by the evaluation
checks' tests in `tests/test_eval_checks.py`.

| Run id (UTC) | Notes |
|---|---|
| 20261220T172506Z | First live run: `%` suffixes, no Attribution section |
| 20261220T173811Z | Second live run: Attribution section; commentary overclaims ("rose across the curve") |
| 20261225T002134Z | First run through `evaluate.py` (batch 20261225T002134Z, commit `cadf5f8`): the BoE lag has caught up (both UK series end on 18 Dec), tables headed "**Table 1**" and "**Table 2: ...**" |
| 20261226T230433Z | Full batch 20261226T230411Z (commit `0e3d31e`), S1: Table 2 rows as plain dates, without "(latest)"/"(baseline)" |
| 20261226T230611Z | Same batch, S4 (Treasury fetch always fails): Table 2 rows "Latest (2026-12-18)" with no data; Data gaps quote "HTTP 503 for month 202612" |
| 20261226T230922Z | Same batch, S9 (no 10y in the feed): 10y row shows a baseline date with no data; commentary says "the 17th and 18th" |

The data in them is public: Bank of England IADB (Open
Government Licence v3.0, statements above) and US Treasury.
