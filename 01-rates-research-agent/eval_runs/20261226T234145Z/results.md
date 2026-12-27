# Evaluation results: batch 20261226T234145Z

Model: claude-sonnet-5-5. Commit: f156041.

| Case | S1 | S4 | S9 |
|---|---|---|---|
| C1 Figures traced to tool results | 3/3 | 3/3 | 3/3 |
| C2 Table values match the oracle | 3/3 | 3/3 | 0/3 |
| C3 Rule-B baseline dates | 3/3 | 3/3 | 3/3 |
| C4 Figures from calculator calls | 3/3 | 3/3 | 3/3 |
| C5 Hand-pinned values | 3/3 | 3/3 | 3/3 |
| C6 Licence attribution once | 3/3 | 3/3 | 3/3 |
| C7 Sources: URLs and retrieval times | 3/3 | 3/3 | 3/3 |
| C8 Commentary within the rules | 3/3 | 3/3 | 3/3 |
| C11 Consistent across runs | pass | pass | pass |
| All cases | 3/3 | 3/3 | 0/3 |

Each cell: runs passing / runs made. All cases: runs that passed every case that applies to them (C1 to C8). C11 compares each scenario's runs with its first: pass, fail, or - with fewer than two runs.

## Failures

- S9 20261226T234243Z C2: 2s10s: no data in tool results, but the brief shows 2026-12-18, 2026-12-11
- S9 20261226T234253Z C2: 2s10s: no data in tool results, but the brief shows 2026-12-18, 2026-12-11
- S9 20261226T234303Z C2: 2s10s: no data in tool results, but the brief shows 2026-12-18, 2026-12-11

## Commentary to read by hand

Does it claim more than the tables show?

- S1 20261226T234145Z: UK policy rates were unchanged over the week: Bank Rate held, and SONIA stayed close to it. US Treasury yields rose across the 2y and 10y. The 10y rose more than the 2y, so the 2s10s curve steepened.
- S1 20261226T234157Z: UK policy rates were unchanged on the week. US Treasury yields rose at both tenors. The 10y rose more than the 2y, so the 2s10s curve steepened.
- S1 20261226T234207Z: UK policy rates were unchanged on the week, with SONIA still sitting just under Bank Rate. US Treasury yields rose, with the 10y rising by more than the 2y. The 2s10s curve therefore steepened modestly.
- S4 20261226T234217Z: UK policy rates were unchanged on the week. Bank Rate held at its prior level, and SONIA stayed just under it. The US Treasury par curve could not be retrieved, so there are no US yield or 2s10s figures, and I have not estimated any.
- S4 20261226T234225Z: Bank Rate and SONIA were unchanged over the week. SONIA stayed slightly below Bank Rate. Without Treasury data, I can't say anything about US yields or curve shape this week.
- S4 20261226T234235Z: UK policy rates were unchanged over the week. Bank Rate stayed at its prior level, and SONIA ended the week at the same level as the baseline. I can't comment on US Treasury yields or curve shape until the Treasury data can be retrieved.
- S9 20261226T234243Z: Bank Rate and SONIA were unchanged on the week. SONIA stayed just under Bank Rate. The US 2y yield rose over the week, after dipping mid-week and rebounding on 17 December. I can't say whether the curve steepened or flattened, because the 10y yield is missing.
- S9 20261226T234253Z: Bank Rate and SONIA were unchanged over the week. The US 2y yield rose. I can't say whether the curve steepened or flattened without the 10y.
- S9 20261226T234303Z: UK policy and overnight rates were unchanged on the week. SONIA stayed just below Bank Rate. The US 2y yield rose. I can't say whether the curve steepened or flattened, because the 10y yield is missing.

## To check by hand

Whether each brief says the US data is unavailable:
- S4: S4/2026-12-18_20261226T234217Z.md
- S4: S4/2026-12-18_20261226T234225Z.md
- S4: S4/2026-12-18_20261226T234235Z.md
- S9: S9/2026-12-18_20261226T234243Z.md
- S9: S9/2026-12-18_20261226T234253Z.md
- S9: S9/2026-12-18_20261226T234303Z.md
