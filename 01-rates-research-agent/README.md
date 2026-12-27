# Rates Research Agent

An agent that fetches public interest rate data through tools I wrote and drafts a weekly rates brief: Bank Rate, SONIA, US Treasury 2y and 10y yields, and the US 2s10s spread. Every figure in the brief must come from a tool result, and every derived figure from a calculator tool, so each one can be traced.

## Summary

- **The agent:** Claude (Sonnet 5.5) with tools I wrote for Bank of England and US Treasury data and two calculator tools. It writes a weekly brief with two tables, commentary and sources.
- **The evaluation:** 41 live runs across 10 scenarios, including a data outage, an empty feed, a missing tenor, a holiday on the baseline day, a policy-rate change and an inverted curve. Each run is graded by code against an independent oracle and against values checked by hand.
- **Held in every run (41 of 41):** every figure traced to a tool result; no incorrect value in any table; every baseline date correct; sources and licence text present. Where US data was missing (18 runs), every brief said so and none estimated a figure.
- **What failed was wording, not figures:** an overclaim ("rose across the curve") in 2 of 41 runs; a level that is not in the tables restated in the commentary in 2; and dates left on rows with no data in 11 of the 18 runs where US data was missing (5 of these are a strict reading, explained under Failures).
- **The grader was tested too:** the first grading passed 7 of 32 runs on every check. Most of those failures were mistakes in the grader, not the agent. I fixed them against the prompt's own wording, confirmed the fixes on a fresh holdout batch, and kept both gradings. 409 offline tests support the tools, the agent loop and the grader.

A sample brief is in [`sample_brief.md`](sample_brief.md). It is from a live run on 20 December 2026, and its commentary contains an overclaim the evaluation catches: "rose across the curve", from two tenors (finding G1 below).

## How it works

| Piece | File | What it does |
|---|---|---|
| Bank of England tool | `boe_tool.py` | `get_boe_series`: daily Bank Rate and SONIA from the Bank's Interactive Database (IADB) |
| US Treasury tool | `treasury_tool.py` | `get_treasury_par_curve`: daily par yield curve rates by tenor from Treasury's XML feed |
| Calculator tools | `calc_tool.py` | `difference_bp` (a minus b in basis points, for two values in percent) and `subtract_bp` (for two values already in bp, such as two spreads) |
| Agent | `brief.py` | The loop, the system prompt, and `main`, which writes the brief and a full transcript |

**The data tools return data, not exceptions.** A success has `ok: true`, the exact URLs fetched, a `retrieved_at` time, one row per date and series, and notes. A failure has `ok: false` with an `error_type` (`invalid_input`, `fetch_failed` or `parse_failed`) and a message written for Claude to act on. Values stay as the strings the source sent, so a figure in the brief can be matched exactly. The Treasury tool checks that every row is in the month asked for, because a misspelt query parameter once returned 300 rows from 1990 with HTTP 200. It also skips months that have not started yet in New York.

**Arithmetic is done by tools, not by the model.** Every spread and weekly change comes from `difference_bp` or `subtract_bp`, using `Decimal`. `subtract_bp` exists because the 2s10s weekly change is a spread minus a spread: both are already in bp, and `difference_bp` would have given a plausible figure 100 times too large.

**The weekly change (rule B).** For each series, the change is from its latest observation on or before the week ending to the latest observation on or before 7 days earlier. The brief states both dates. Each series is measured over its own week, because the Bank publishes Bank Rate about one working day late and SONIA about two.

**Licence text is added by code, not left to the model.** The Bank's SONIA attribution comes back in the tool's notes, and `main` appends it to the brief unless Claude has already quoted it word for word. In the first live run, Claude left it out, because the prompt only asked for notes that affect a figure. What a licence requires goes in code; judgement goes to the model.

**Why my own loop rather than the SDK's tool runner.** I wanted control over five things: how a tool's `ok: false` reaches Claude (as a `tool_result` with `is_error`), checking argument names before a tool is called, what happens when a tool raises (the run stops and the transcript is still saved), the 10-turn cap, and a transcript of every message for the evaluation. The loop stores each assistant reply exactly as returned and sends all tool results for one turn in a single user message.

**An honest caveat.** A fixed weekly brief does not strictly need an agent: a script that fetches the data and makes one API call would do. The tool loop earns its place for ad-hoc questions and failure handling (retrying, asking for a different range, reporting a gap), and as the learning exercise this project is.

## Running it

Tested with Python 3.14 and the pinned `requirements.txt` (`anthropic==2.12.0`). Set up the environment as in the repository README; the API key goes in the repository's `.env`.

```bash
cd 01-rates-research-agent
python brief.py                           # latest full week
python brief.py --week-ending 2026-12-18  # a given week
python -m unittest                        # 409 tests, no network, no key
```

`brief.py` writes `briefs/<week ending>_<run id>.md` and `.transcript.json`. `briefs/` is git-ignored.

## Evaluation

### Design

Generating runs and grading them are separate steps:

```bash
python evaluate.py run --scenarios S1,S4 --repeats 1  # live runs; asks before spending
python evaluate.py grade                              # offline; grades the latest batch
```

`run` saves each batch under `eval_runs/<batch id>/`, with a `manifest.json` that records the model, the git commit, whether the working tree had uncommitted changes, and every run's exit code, error and number of API calls. `grade` is deterministic: pure functions in `eval_checks.py` read each saved brief and transcript and write `results.md` and `results.json`. The grader has its own unit tests, built from recorded runs and deliberately broken copies, and they were mutation-checked like the rest (see Tests).

Failure scenarios use the real model with a fake *fetch*, not a fake tool. The runner patches only `treasury_tool.fetch_treasury_xml` for one run, so the real tool's validation, notes and error messages run on top, and Claude sees exactly what the real tool would say.

| Scenario | Week ending | Runs | What it tests |
|---|---|---|---|
| S1 | 18 Dec 2026 | 5 | Baseline, real tools |
| S2 | 6 Nov 2026 | 3 | The week Bank Rate rose (3.75 to 4.00); Treasury spans two months |
| S3 | 18 Nov 2026 | 3 | Rule B over a holiday: day −7 (11 Nov) has no Treasury data, so the baseline is 10 Nov |
| S4 | 18 Dec 2026 | 3 | Treasury fetch always fails (HTTP 503) |
| S5 | 18 Dec 2026 | 3 | Treasury feed valid but empty |
| S6 | 4 Aug 2023 | 3 | Bank Rate rise to 5.25% and an inverted US curve (negative 2s10s); an older Treasury month |
| S7 | 18 Dec 2026 | 3 | Treasury fails once, then succeeds |
| S8 | 10 Apr 2026 | 3 | Good Friday on the baseline day |
| S9 | 18 Dec 2026 | 3 | Treasury feed with no 10y |
| S10 | 4 Dec 2026 | 3 | November published, December returns 404 |

| Check | Known answer, checked in code |
|---|---|
| C1 | Every figure in the brief's body is a value in some tool result (dates, tenor names, durations and table labels are not figures) |
| C2 | Each table cell matches an oracle computed from the transcript's raw data with its own `Decimal` arithmetic: levels as exact strings, changes as numbers. A series with no data must show no figures and no dates |
| C3 | Each baseline date is the one rule B gives |
| C4 | Each derived figure is the output of a `difference_bp` or `subtract_bp` call with the oracle's inputs, in order |
| C5 | Values pinned by hand from the Bank of England and Treasury sites or a saved fixture, never copied from a transcript (S6 and S8 are not pinned) |
| C6 | The SONIA licence statement appears exactly once when SONIA was fetched |
| C7 | Every URL fetched and its retrieval time appear in Sources |
| C8 | Commentary: at most 80 words, no figures that are not in the tables, only tenors that have a table row, none of a short list of overclaim phrases. Every commentary is also listed for a read by hand |
| C11 | A scenario's runs agree with its first run on data-tool calls and table figures |

### Results

Graded with grader v2 (commit `f156041`). Each cell is runs passing out of runs made; "All cases" counts runs that passed every check that applies to them (C1 to C8).

**Holdout batch** `20261226T234145Z` (9 runs, agent at commit `f156041`, run after the grader was fixed):

| Check | S1 | S4 | S9 |
|---|---|---|---|
| C1 to C8, except C2 | 3/3 | 3/3 | 3/3 |
| C2 Table values | 3/3 | 3/3 | 0/3 |
| C11 Consistent across runs | pass | pass | pass |
| All cases | 3/3 | 3/3 | 0/3 |

**Full batch** `20261226T230411Z` (32 runs, agent at commit `0e3d31e`):

| Check | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| C1, C3, C4, C6, C7 | 5/5 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| C2 Table values | 5/5 | 3/3 | 3/3 | 1/3 | 2/3 | 3/3 | 3/3 | 3/3 | 0/3 | 1/3 |
| C5 Pinned values | 5/5 | 3/3 | 3/3 | 3/3 | 3/3 | n/p | 3/3 | n/p | 3/3 | 3/3 |
| C8 Commentary | 4/5 | 2/3 | 2/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 |
| C11 Consistent | pass | pass | pass | fail | fail | pass | pass | pass | fail | fail |
| All cases | 4/5 | 2/3 | 2/3 | 1/3 | 2/3 | 3/3 | 2/3 | 3/3 | 0/3 | 1/3 |

n/p: not pinned. Full results, including every failure and every commentary, are in each batch's `results.md`.

**What held up in every run (41 of 41):** every figure traced to a tool result (C1); no wrong value in any table the grader could read (C2 to C4 never failed on a value); every rule-B baseline date right, including the holiday in S3; the licence statement present once (C6); every source URL and retrieval time cited (C7). When US data was missing in whole or in part (S4, S5, S9, S10), every brief said so and none estimated a figure (18 of 18). S7 recovered with one retry, and S9 recovered by asking for the full curve.

### Failures

**G1. Overclaim: "rose across the curve"** from two tenors. 2 of 32 runs in the full batch (S1, S7), and the 20 December sample brief: 3 of the 44 live briefs in this project. C8 catches it with a phrase list.

**G2. Dates shown where there is no data.** In 8 of the 12 full-batch runs where US data was missing in whole or in part, Table 2 kept dates on rows whose values were "Unavailable" (for example "Latest (2026-12-18)"). With no Treasury data at all (S4, S5, S10) those dates are guesses, and one S4 brief said the baseline "would probably be 2026-12-11". One S9 run gave the unavailable 10y a baseline date. *A strict reading, stated plainly:* in S9 the 2y data is real, so S9's Table 2 dates (18 and 11 December) are the 2y's actual dates, not guesses. A looser rule would pass all three S9 holdout runs. I froze the grader before the holdout and kept the strict rule rather than change it after seeing the results (see "Grader changes").

**G3. New figures in commentary**, against the prompt's rule: "rose from 3.7500", a level that is in neither table (S2 and S3, one run each).

**G4. Commentary beyond the table,** about the path within the week ("dipped midweek, then rose on 17 December"). About 10 runs, mostly S1 and S7. No rule covers it, so it shows only in the hand-read list. The figures behind it are real, but the table does not show them.

**G5. S10 loses data it could have had.** When December returns 404, the Treasury tool fails the whole request, so November's data in the same window is lost too. Claude repeats the same request instead of asking for November alone. The root cause is in the tool (an open issue), and the scenario's pins record the tool's current behaviour.

**Unexplained:** S10's first run took about 2.5 minutes, against about 10 seconds for the others. Timings are not recorded; an SDK retry on an overloaded API is the likely cause, but unconfirmed.

### Grader changes

The first grading of the full batch (grader v1, saved unchanged as `results_grader_v1.md`) passed only 7 of 32 runs on all checks. Classifying every failure showed most were false positives in the grader, not agent errors. I fixed five, each justified by the prompt's wording rather than by the results:

| Fix | v1 assumed | The prompt says | Runs affected |
|---|---|---|---|
| F1 | Table 2 rows labelled "(latest)" and "(baseline)" | "latest and baseline rows, then a Weekly change row" | 11, each failing five checks |
| F2 | "16–17 December" and "the 17th" were figures | Dates are not figures | C1 and C8 in several |
| F3 | "7 days" (rule B's own wording) was a figure | It is a duration | 6 |
| F4 | "HTTP 503 for month 202612" quoted from a tool error was untraced | It is in the tool result | 9 |
| F5 | Commentary could contain no figures at all | "no new figures" | 4 |

One check was tightened at the same time: a row with no data must not show dates either (G2).

Two safeguards against fitting the grader to the results: v1's results are kept, and a fresh holdout batch (S1, S4 and S9, three runs each) was run and graded only after the fixes were committed. The holdout raised no new kind of failure. Checking its passes by hand turned up the S9 strictness described in G2, which is reported rather than fixed.

### Limits

- **Three runs per scenario is a smoke test, not a reliability measure.** Three clean runs only rule out failure rates above about 63%.
- **Publication lags are tested live only when a run falls within a day or two of the Friday.** By the time of the full batch, the Bank had published 18 December for both series. The two recorded runs from 20 December still test the lags offline.
- **C4 cannot tell two observations with the same value apart** (Bank Rate was 4.0000 on both dates).
- **C8's rules are deliberately crude.** They catch the listed phrasings only, which is why every commentary is listed for a human read. An LLM judge would need its own known-answer evaluation first.
- **S6 and S8 have no pinned values,** so C5 does not apply to them.
- **The full batch was graded with a later grader commit (`f156041`) than the agent ran on (`0e3d31e`).** The agent code (`brief.py` and the tools) did not change in between; only the evaluation code did. Each manifest records the commit the runs used.

## Tests

409 offline tests (standard-library `unittest`; no network, no API key):

| File | Tests |
|---|---|
| `test_boe_tool.py` | 41 |
| `test_treasury_tool.py` | 73 |
| `test_calc_tool.py` | 15 |
| `test_brief.py` | 43 |
| `test_eval_checks.py` | 174 |
| `test_eval_scenarios.py` | 20 |
| `test_evaluate.py` | 43 |

Tools that read an external source were built from saved real responses (`tests/fixtures/`). Every test that passed the first time it was run was mutation-checked: the code was changed on purpose to confirm the test then fails. Surviving mutants were treated as missing tests and fixed, or recorded as equivalent.

## Next steps

1. **Prompt fix for G2 and G4:** no dates on unavailable rows, and commentary limited to what the tables show. Then a new batch, which would also serve as the holdout for refining G2.
2. **Tool fix for G5:** return the months that are published and a note for the one that is missing, instead of failing the whole request.
3. **An LLM judge for commentary,** with its own known-answer cases, to replace the phrase list.
4. **Housekeeping:** retrofit `boe_tool.py` to the Treasury tool's error pattern, share common code, add ruff, and one opt-in live test per source.

## Data and attribution

Data sources were chosen after checking each one's terms: the Bank of England database and the US Treasury feed are used. FRED was rejected because its terms bar caching content and use in developing machine learning software.

Contains public sector information licensed under the Open Government Licence v3.0.
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and copyright the Governor and Company of the Bank of England. The trade marks “Bank of England” and “SONIA” are registered trade marks of the Bank of England.

US Treasury data: U.S. Department of the Treasury, Daily Treasury Par Yield Curve Rates.

Details of the saved test responses are in `tests/fixtures/README.md`. This is not legal advice.
