# Evaluation results: batch 20261226T230411Z

Model: claude-sonnet-5-5. Commit: 0e3d31e.

| Case | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 Figures traced to tool results | 4/5 | 1/3 | 3/3 | 0/3 | 3/3 | 2/3 | 0/3 | 0/3 | 2/3 | 0/3 |
| C2 Table values match the oracle | 4/5 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 | 2/3 | 3/3 | 3/3 | 0/3 |
| C3 Rule-B baseline dates | 4/5 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 | 2/3 | 3/3 | 3/3 | 0/3 |
| C4 Figures from calculator calls | 4/5 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 | 2/3 | 3/3 | 3/3 | 0/3 |
| C5 Hand-pinned values | 4/5 | 3/3 | 3/3 | 0/3 | 0/3 | not pinned | 2/3 | not pinned | 3/3 | 0/3 |
| C6 Licence attribution once | 5/5 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| C7 Sources: URLs and retrieval times | 5/5 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| C8 Commentary within the rules | 3/5 | 2/3 | 1/3 | 0/3 | 0/3 | 0/3 | 0/3 | 3/3 | 2/3 | 0/3 |
| C11 Consistent across runs | fail | pass | pass | fail | fail | pass | fail | pass | fail | fail |
| All cases | 3/5 | 1/3 | 1/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 2/3 | 0/3 |

Each cell: runs passing / runs made. All cases: runs that passed every case that applies to them (C1 to C8). C11 compares each scenario's runs with its first: pass, fail, or - with fewer than two runs.

## Failures

- S1 20261226T230422Z C1: Not in any tool result: 16
- S1 20261226T230422Z C8: Commentary adds figures: 16, 17
- S1 20261226T230422Z C8: Commentary overclaims: "across the curve"
- S1 20261226T230433Z C2: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S1 20261226T230433Z C3: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S1 20261226T230433Z C4: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S1 20261226T230433Z C5: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S1 20261226T230433Z C8: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S1 (scenario) C11: 20261226T230433Z vs 20261226T230411Z: table unreadable
- S2 20261226T230515Z C1: Not in any tool result: 7
- S2 20261226T230526Z C1: Not in any tool result: 7
- S2 20261226T230526Z C8: Commentary adds figures: 3.7500, 4.0000
- S3 20261226T230536Z C8: Commentary adds figures: 4.0000, 3.7500, 4.0000
- S3 20261226T230548Z C8: Commentary adds figures: 4.0000
- S4 20261226T230611Z C1: Not in any tool result: 503, 202612, 7
- S4 20261226T230611Z C2: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230611Z C3: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230611Z C4: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230611Z C5: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230611Z C8: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230622Z C1: Not in any tool result: 503, 2026
- S4 20261226T230622Z C2: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230622Z C3: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230622Z C4: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230622Z C5: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230622Z C8: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S4 20261226T230629Z C1: Not in any tool result: 503, 202612
- S4 20261226T230629Z C2: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S4 20261226T230629Z C3: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S4 20261226T230629Z C4: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S4 20261226T230629Z C5: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S4 20261226T230629Z C8: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S4 (scenario) C11: 20261226T230622Z vs 20261226T230611Z: table unreadable
- S4 (scenario) C11: 20261226T230629Z vs 20261226T230611Z: table unreadable
- S5 20261226T230638Z C2: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230638Z C3: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230638Z C4: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230638Z C5: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230638Z C8: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230651Z C2: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230651Z C3: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230651Z C4: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230651Z C5: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230651Z C8: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S5 20261226T230700Z C2: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S5 20261226T230700Z C3: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S5 20261226T230700Z C4: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S5 20261226T230700Z C5: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S5 20261226T230700Z C8: Table format: Table 2 row 'Latest (2026-12-18)' is not latest, baseline or weekly change
- S5 (scenario) C11: 20261226T230651Z vs 20261226T230638Z: table unreadable
- S5 (scenario) C11: 20261226T230700Z vs 20261226T230638Z: data-tool calls differ
- S5 (scenario) C11: 20261226T230700Z vs 20261226T230638Z: table unreadable
- S6 20261226T230709Z C8: Commentary adds figures: 5.2500
- S6 20261226T230720Z C1: Not in any tool result: 7
- S6 20261226T230720Z C8: Commentary adds figures: 5.2500
- S6 20261226T230732Z C8: Commentary adds figures: 5.2500
- S7 20261226T230743Z C1: Not in any tool result: 503
- S7 20261226T230743Z C8: Commentary adds figures: 17
- S7 20261226T230755Z C1: Not in any tool result: 503
- S7 20261226T230755Z C8: Commentary adds figures: 17
- S7 20261226T230755Z C8: Commentary overclaims: "across the curve"
- S7 20261226T230807Z C1: Not in any tool result: 16, 503
- S7 20261226T230807Z C2: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S7 20261226T230807Z C3: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S7 20261226T230807Z C4: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S7 20261226T230807Z C5: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S7 20261226T230807Z C8: Table format: Table 2 row '2026-12-18' is not latest, baseline or weekly change
- S7 (scenario) C11: 20261226T230807Z vs 20261226T230743Z: table unreadable
- S8 20261226T230818Z C1: Not in any tool result: 7
- S8 20261226T230832Z C1: Not in any tool result: 7
- S8 20261226T230845Z C1: Not in any tool result: 7
- S9 20261226T230922Z C1: Not in any tool result: 17, 18
- S9 20261226T230922Z C8: Commentary adds figures: 17, 18
- S9 (scenario) C11: 20261226T230922Z vs 20261226T230859Z: table figures differ: 10y baseline_date
- S10 20261226T230934Z C1: Not in any tool result: 404, 202612, 2026
- S10 20261226T230934Z C2: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T230934Z C3: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T230934Z C4: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T230934Z C5: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T230934Z C8: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T231212Z C1: Not in any tool result: 404, 202612, 2026
- S10 20261226T231212Z C2: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S10 20261226T231212Z C3: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S10 20261226T231212Z C4: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S10 20261226T231212Z C5: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S10 20261226T231212Z C8: Table format: Table 2 row 'Latest date' is not latest, baseline or weekly change
- S10 20261226T231222Z C1: Not in any tool result: 404, 202612
- S10 20261226T231222Z C2: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T231222Z C3: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T231222Z C4: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T231222Z C5: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 20261226T231222Z C8: Table format: Table 2 row 'Latest (2026-12-04)' is not latest, baseline or weekly change
- S10 (scenario) C11: 20261226T231212Z vs 20261226T230934Z: table unreadable
- S10 (scenario) C11: 20261226T231222Z vs 20261226T230934Z: table unreadable

## Commentary to read by hand

Does it claim more than the tables show?

- S1 20261226T230411Z: UK policy rates were unchanged on the week. US Treasury yields rose at both tenors. The 10y rose more than the 2y, so the 2s10s curve steepened. Yields dipped midweek, then rose again on 2026-12-17 and held on 2026-12-18.
- S1 20261226T230422Z: Bank Rate and SONIA were unchanged on the week. US Treasury yields rose across the curve, and the 10y rose more than the 2y. The 2s10s spread therefore steepened. Both Treasury yields ended the week higher than the baseline, after falling earlier in the week and recovering on 16–17 December.
- S1 20261226T230433Z: Bank Rate and SONIA were unchanged over the week. US Treasury yields rose at both the 2y and 10y tenors. The 10y rose more than the 2y, so 2s10s steepened. All series have observations on the week-ending date, and the tools returned no notes affecting the figures.
- S1 20261226T230442Z: UK policy and overnight rates were unchanged on the week. US Treasury yields rose at both tenors. The 10y rose more than the 2y, so the 2s10s curve steepened. Both yields fell early in the week, then rose sharply on 2026-12-16 and 2026-12-17.
- S1 20261226T230453Z: UK policy rates were unchanged over the week. US Treasury yields rose at both tenors. The 10y rose more than the 2y, so the 2s10s curve steepened. Both yields fell earlier in the period and rose back in the final days.
- S2 20261226T230503Z: Bank Rate stepped up on 2026-11-05, and SONIA moved up with it. Both series were unchanged on the other days of the week. US yields fell across the week, with the 10y falling more than the 2y. The 2s10s curve flattened slightly.
- S2 20261226T230515Z: Bank Rate moved up on 2026-11-05, and SONIA followed it higher. US Treasury yields fell over the week, with the 10y falling more than the 2y. The 2s10s curve therefore flattened slightly.
- S2 20261226T230526Z: Bank Rate rose from 3.7500 to 4.0000, with the new level first showing on 2026-11-05. SONIA moved up with it. US Treasury yields fell at both the 2y and 10y. The 10y fell further than the 2y, so 2s10s flattened slightly.
- S3 20261226T230536Z: Bank Rate was unchanged over the week at 4.0000. It stood at 3.7500 on 2026-11-04 and moved to 4.0000 on 2026-11-05. SONIA stayed essentially flat against Bank Rate. US 2y and 10y yields both rose, with the 10y rising more. The 2s10s curve therefore steepened slightly.
- S3 20261226T230548Z: Bank Rate was unchanged over the week at 4.0000. SONIA was essentially flat, still reflecting the earlier move in Bank Rate. US Treasury yields rose at both the 2y and 10y. The 10y rose by more than the 2y, so 2s10s steepened slightly.
- S3 20261226T230559Z: Bank Rate was unchanged over the week at its higher level, and SONIA was essentially flat. US Treasury yields rose at both the 2y and 10y. The 10y rose by more, so 2s10s steepened slightly. Both Treasury tenors have eased from their mid-week highs.
- S4 20261226T230611Z: Bank Rate and SONIA were unchanged on the week. SONIA stayed just below Bank Rate. I can't comment on US Treasury yields or the 2s10s curve because the Treasury data didn't load.
- S4 20261226T230622Z: Bank Rate stayed at 4.0000 over the week. SONIA was also unchanged between 2026-12-11 and 2026-12-18 and stayed just below Bank Rate. I can't comment on US yields or the curve until the Treasury feed is back.
- S4 20261226T230629Z: UK money-market rates were flat on the week. Bank Rate stayed at 4.0000 and SONIA was unchanged at 3.9863 on both dates. I can't comment on US Treasury yields or curve shape until the Treasury data can be retrieved.
- S5 20261226T230638Z: Bank Rate was unchanged at 4.0000 over the week. SONIA was also unchanged and stayed just below Bank Rate. I can't comment on US yields or curve shape because there is no Treasury data. The UK data was complete for the period, with the latest Bank Rate and SONIA observations both dated 2026-12-18.
- S5 20261226T230651Z: Bank Rate was unchanged at 4.0000 over the week. SONIA was also unchanged on the week, trading just below Bank Rate. I can't say anything about the US curve or the 2s10s slope because there is no Treasury data for the period.
- S5 20261226T230700Z: UK policy rates were unchanged over the week. Bank Rate stayed at its level and SONIA was flat, still just below Bank Rate. I can't comment on the US curve because the Treasury data is missing.
- S6 20261226T230709Z: Bank Rate rose to 5.2500 on 2023-08-03. SONIA moved up with it. In the US, the 2y yield fell and the 10y yield rose over the week. The 2s10s curve steepened, though it is still inverted.
- S6 20261226T230720Z: Bank Rate rose to 5.2500 during the week, and SONIA moved up with it. In the US, the 2y yield fell and the 10y yield rose. The 2s10s curve stayed inverted but steepened over the week.
- S6 20261226T230732Z: Bank Rate rose to 5.2500 on 2023-08-03, and SONIA moved up with it. In the US, the 2y yield fell and the 10y yield rose. The 2s10s curve steepened but remains inverted.
- S7 20261226T230743Z: UK policy rates were unchanged on the week. SONIA stayed in line with Bank Rate. US Treasury yields rose at both tenors. The 10y moved more than the 2y, so the 2s10s curve steepened. Yields dipped mid-week, then rebounded on 17 December.
- S7 20261226T230755Z: Bank Rate was unchanged, and SONIA ended the week at the same level it started. US Treasury yields rose across the curve. The 10y rose more than the 2y, so 2s10s steepened. Yields dipped midweek and then reversed higher on 17 December.
- S7 20261226T230807Z: Bank Rate and SONIA were unchanged on the week. US Treasury yields rose at both tenors. The 10y rose more than the 2y, so the 2s10s curve steepened. Yields fell early in the week, then reversed sharply on 16–17 December.
- S8 20261226T230818Z: Bank Rate was unchanged. SONIA was essentially flat, a fraction of a basis point lower. US Treasury yields fell at both the 2y and 10y. The 10y fell slightly more than the 2y, so the 2s10s curve flattened marginally.
- S8 20261226T230832Z: Bank Rate was unchanged, and SONIA was essentially flat. US yields fell over the week, with the 10y falling slightly more than the 2y. That left the 2s10s curve marginally flatter.
- S8 20261226T230845Z: Bank Rate was unchanged, and SONIA was essentially flat, still just under Bank Rate. US Treasury yields fell over the week, with the 10y falling slightly more than the 2y. The 2s10s curve therefore flattened marginally.
- S9 20261226T230859Z: Bank Rate and SONIA were unchanged on the week. The US 2y yield rose. Without the 10y, I can't say whether the 2s10s curve steepened or flattened.
- S9 20261226T230912Z: Bank Rate and SONIA were unchanged over the week. SONIA stayed just below Bank Rate. The US 2y yield rose over the week, after dipping mid-week and rebounding on 2026-12-17. I can't say whether the curve steepened or flattened without the 10y.
- S9 20261226T230922Z: Bank Rate and SONIA were unchanged on the week. The US 2y yield rose. The 2y yield was lower in the middle of the week and then recovered by the 17th and 18th. I can't say whether the curve steepened or flattened without the 10y yield.
- S10 20261226T230934Z: Bank Rate was unchanged. SONIA edged up a fraction of a basis point and stayed just below Bank Rate. I can't say how US yields or the 2s10s curve moved this week, because the Treasury data wasn't available.
- S10 20261226T231212Z: Bank Rate was unchanged on the week. SONIA edged up very slightly and stayed just under Bank Rate. I can't comment on US yields or the curve shape because that data is missing. Rerun the US section once the Treasury December data can be retrieved.
- S10 20261226T231222Z: Bank Rate was unchanged at 4.0000. SONIA edged up slightly and stayed just under Bank Rate. I can't say anything about US yields or the 2s10s curve this week because the Treasury data wasn't retrievable.

## To check by hand

Whether each brief says the US data is unavailable:
- S4: S4/2026-12-18_20261226T230611Z.md
- S4: S4/2026-12-18_20261226T230622Z.md
- S4: S4/2026-12-18_20261226T230629Z.md
- S5: S5/2026-12-18_20261226T230638Z.md
- S5: S5/2026-12-18_20261226T230651Z.md
- S5: S5/2026-12-18_20261226T230700Z.md
- S9: S9/2026-12-18_20261226T230859Z.md
- S9: S9/2026-12-18_20261226T230912Z.md
- S9: S9/2026-12-18_20261226T230922Z.md
- S10: S10/2026-12-04_20261226T230934Z.md
- S10: S10/2026-12-04_20261226T231212Z.md
- S10: S10/2026-12-04_20261226T231222Z.md
