"""Run the evaluation scenarios and grade them.

    python evaluate.py run [--scenarios S1,S3] [--repeats N]
    python evaluate.py grade [--batch BATCH_ID]

Each batch goes to eval_runs/<batch_id>/: one folder per
scenario, holding main's own brief and transcript files, and
manifest.json, rewritten after every run.
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import anthropic
from dotenv import load_dotenv

import brief
import treasury_tool
from eval_checks import (
    CheckResult,
    check_attribution,
    check_baseline_dates,
    check_commentary,
    check_consistency,
    check_calculations,
    check_figures_traced,
    check_pinned,
    check_sources,
    check_table_values,
    extract_commentary,
)
from eval_scenarios import SCENARIOS

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
EVAL_RUNS = HERE / "eval_runs"
CALLS_PER_RUN = 4  # roughly, from the two live runs
_ONE_SECOND = timedelta(seconds=1)


def select(names: str | None, repeats: int | None) -> list[tuple]:
    """(scenario, repeats) pairs, in SCENARIOS order.

    names is a comma-separated list such as "S1,S3" (None for
    all); repeats overrides every scenario's own count.
    """
    if repeats is not None and repeats < 1:
        raise ValueError("--repeats must be at least 1")
    wanted = None
    if names is not None:
        wanted = {name.strip() for name in names.split(",")}
        unknown = sorted(wanted - {s.name for s in SCENARIOS})
        if unknown:
            raise ValueError(
                f"Unknown scenario {', '.join(unknown)}; choose from "
                + ", ".join(s.name for s in SCENARIOS)
            )
    return [(s, repeats or s.repeats) for s in SCENARIOS
            if wanted is None or s.name in wanted]


def plan_text(selection: list[tuple]) -> str:
    lines = [
        f"{s.name}: {n} run{'' if n == 1 else 's'}, "
        f"week ending {s.week_ending}"
        for s, n in selection
    ]
    runs = sum(n for _, n in selection)
    lines.append(f"Total: {runs} run{'' if runs == 1 else 's'}, "
                 f"about {runs * CALLS_PER_RUN} API calls")
    return "\n".join(lines)


def run_batch(selection, client, out_root: Path, clock, git_info) -> Path:
    """Run every (scenario, repeats) pair; return the batch folder.

    Each run gets its own `now`, at least a second after the
    previous one, because main's run id has one-second
    resolution and main overwrites files of the same name.
    """
    started = clock()
    batch_id = _stamp(started)
    batch_dir = out_root / batch_id
    batch_dir.mkdir(parents=True)
    info = git_info()
    manifest = {
        "batch_id": batch_id,
        "model": brief.MODEL,
        "commit": info["commit"],
        "dirty": info["dirty"],
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": None,
        "runs": [],
    }
    _write_manifest(batch_dir, manifest)
    previous = None
    for scenario, repeats in selection:
        for repeat in range(1, repeats + 1):
            now = clock()
            if previous is not None and now < previous + _ONE_SECOND:
                now = previous + _ONE_SECOND
            previous = now
            record = _run_one(scenario, repeat, client, batch_dir, now)
            manifest["runs"].append(record)
            _write_manifest(batch_dir, manifest)
            print(f"{scenario.name} {repeat}/{repeats}: "
                  f"exit {record['exit_code']}"
                  + (f", {record['error']}" if record["error"] else ""))
    manifest["finished_at"] = clock().isoformat(timespec="seconds")
    _write_manifest(batch_dir, manifest)
    return batch_dir


def _run_one(scenario, repeat: int, client, batch_dir: Path, now) -> dict:
    out_dir = batch_dir / scenario.name
    run_id = _stamp(now)
    record = {"scenario": scenario.name, "repeat": repeat, "run_id": run_id,
              "brief": None, "transcript": None, "exit_code": None,
              "error": None, "api_calls": None}
    real = treasury_tool.fetch_treasury_xml
    fetch = scenario.fetch(real) if scenario.fetch else real
    try:
        with patch.object(treasury_tool, "fetch_treasury_xml", fetch):
            record["exit_code"] = brief.main(
                ["--week-ending", scenario.week_ending],
                client=client, now=now, out_dir=out_dir,
            )
    except SystemExit as exc:  # argparse usage error inside main
        record["exit_code"] = exc.code
        record["error"] = f"SystemExit: {exc.code}"
    except Exception as exc:  # deliberate: record any crash, keep going
        record["error"] = f"{type(exc).__name__}: {exc}"
    for key, suffix in (("brief", ".md"), ("transcript", ".transcript.json")):
        found = sorted(out_dir.glob(f"*_{run_id}{suffix}"))
        if found:
            record[key] = f"{scenario.name}/{found[0].name}"
    if record["transcript"]:
        transcript = json.loads((batch_dir / record["transcript"]).read_text())
        record["api_calls"] = sum(
            1 for m in transcript["messages"] if m["role"] == "assistant"
        )
    return record


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _write_manifest(batch_dir: Path, manifest: dict) -> None:
    (batch_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


def git_info() -> dict:
    """The repo's short commit and whether code differs from it.

    eval_runs/ is excluded, so earlier batches don't count as
    uncommitted code. --no-optional-locks stops status taking
    the index lock.
    """
    status = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(REPO), "status",
         "--porcelain", "--", ".",
         ":(exclude)01-rates-research-agent/eval_runs"],
        capture_output=True, text=True, check=True,
    ).stdout
    commit = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return {"commit": commit, "dirty": bool(status.strip())}


CASE_NAMES = {
    "C1": "Figures traced to tool results",
    "C2": "Table values match the oracle",
    "C3": "Rule-B baseline dates",
    "C4": "Figures from calculator calls",
    "C5": "Hand-pinned values",
    "C6": "Licence attribution once",
    "C7": "Sources: URLs and retrieval times",
    "C8": "Commentary within the rules",
}

# Scenarios where a person must read whether the brief says the
# US data is unavailable (C9/C10's wording; figures are C2/C5).
HAND_CHECK = ("S4", "S5", "S9", "S10")


def latest_batch(out_root: Path) -> Path:
    """The newest batch folder (by name, a UTC stamp) with a manifest."""
    batches = sorted(path.parent for path in out_root.glob("*/manifest.json"))
    if not batches:
        raise FileNotFoundError(f"No batch with a manifest in {out_root}")
    return batches[-1]


def _cases(scenario) -> list[str]:
    """Cases that apply to a run of scenario: all, except C5
    where nothing is pinned."""
    return [case for case in CASE_NAMES if case != "C5" or scenario.pins]


def grade_run(batch_dir: Path, record: dict, scenario) -> list:
    """Every case in CASE_NAMES for one run (C5 only with pins).

    A run without a brief and transcript fails every case that
    applies, with its error or exit code as the detail, so a
    crash counts against the agent rather than vanishing.
    """
    if not (record["brief"] and record["transcript"]):
        reason = record["error"] or f"no brief: exit {record['exit_code']}"
        return [CheckResult(case, False, (reason,))
                for case in _cases(scenario)]
    brief_text = (batch_dir / record["brief"]).read_text(encoding="utf-8")
    transcript = json.loads(
        (batch_dir / record["transcript"]).read_text(encoding="utf-8"))
    results = [
        check_figures_traced(brief_text, transcript),
        check_table_values(brief_text, transcript),
        check_baseline_dates(brief_text, transcript),
        check_calculations(brief_text, transcript),
    ]
    if scenario.pins:
        results.append(check_pinned(brief_text, transcript, scenario.pins))
    results.append(check_attribution(brief_text, transcript))
    results.append(check_sources(brief_text, transcript))
    results.append(check_commentary(brief_text))
    return results


def grade_batch(batch_dir: Path) -> dict:
    """Pass counts per scenario and case, and every failure."""
    manifest = json.loads((batch_dir / "manifest.json").read_text())
    by_name = {s.name: s for s in SCENARIOS}
    unknown = sorted({r["scenario"] for r in manifest["runs"]} - set(by_name))
    if unknown:
        raise ValueError(f"Unknown scenario in manifest: {', '.join(unknown)}")
    present = {r["scenario"] for r in manifest["runs"]}
    scenarios = {
        s.name: {"runs": 0, "pinned": bool(s.pins), "all_cases": 0,
                 "cases": dict.fromkeys(_cases(s), 0), "consistency": None}
        for s in SCENARIOS if s.name in present
    }
    failures = {name: [] for name in scenarios}
    with_brief = {name: [] for name in scenarios}
    for record in manifest["runs"]:
        name = record["scenario"]
        counts = scenarios[name]
        counts["runs"] += 1
        results = grade_run(batch_dir, record, by_name[name])
        for result in results:
            if result.passed:
                counts["cases"][result.case] += 1
                continue
            for detail in result.details:
                failures[name].append({"scenario": name,
                                       "run_id": record["run_id"],
                                       "case": result.case, "detail": detail})
        if all(result.passed for result in results):
            counts["all_cases"] += 1
        if record["brief"] and record["transcript"]:
            with_brief[name].append((
                record["run_id"],
                (batch_dir / record["brief"]).read_text(encoding="utf-8"),
                json.loads((batch_dir / record["transcript"])
                           .read_text(encoding="utf-8")),
            ))
    # C11 is per scenario: its failures follow the scenario's runs.
    for name, runs in with_brief.items():
        consistency = check_consistency(runs)
        if consistency is None:
            continue
        scenarios[name]["consistency"] = {
            "passed": consistency.passed, "details": list(consistency.details)}
        if not consistency.passed:
            failures[name] += [{"scenario": name, "run_id": "(scenario)",
                                "case": "C11", "detail": detail}
                               for detail in consistency.details]
    return {"batch_id": manifest["batch_id"], "model": manifest["model"],
            "commit": manifest["commit"], "dirty": manifest["dirty"],
            "scenarios": scenarios,
            "failures": [f for name in scenarios for f in failures[name]],
            "commentaries": [
                {"scenario": r["scenario"], "run_id": r["run_id"],
                 "text": extract_commentary(
                     (batch_dir / r["brief"]).read_text(encoding="utf-8"))}
                for r in manifest["runs"] if r["brief"]
            ],
            "hand_check": [
                {"scenario": r["scenario"], "brief": r["brief"]}
                for r in manifest["runs"]
                if r["scenario"] in HAND_CHECK and r["brief"]
            ]}


def _consistency_cell(consistency: dict | None) -> str:
    if consistency is None:
        return "-"
    return "pass" if consistency["passed"] else "fail"


def results_markdown(results: dict) -> str:
    names = list(results["scenarios"])
    commit = results["commit"]
    if results["dirty"]:
        commit += (" (uncommitted changes: results may not match "
                   "this commit)")
    lines = [
        f"# Evaluation results: batch {results['batch_id']}",
        "",
        f"Model: {results['model']}. Commit: {commit}.",
        "",
        "| Case | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    for case, title in CASE_NAMES.items():
        cells = []
        for name in names:
            counts = results["scenarios"][name]
            if case in counts["cases"]:
                cells.append(f"{counts['cases'][case]}/{counts['runs']}")
            else:
                cells.append("not pinned" if case == "C5" else "-")
        lines.append(f"| {case} {title} | " + " | ".join(cells) + " |")
    lines.append("| C11 Consistent across runs | " + " | ".join(
        _consistency_cell(results["scenarios"][n]["consistency"])
        for n in names) + " |")
    lines.append("| All cases | " + " | ".join(
        f"{results['scenarios'][n]['all_cases']}/{results['scenarios'][n]['runs']}"
        for n in names) + " |")
    lines += [
        "",
        "Each cell: runs passing / runs made. All cases: runs that "
        "passed every case that applies to them (C1 to C8). C11 "
        "compares each scenario's runs with its first: pass, fail, "
        "or - with fewer than two runs.",
        "",
        "## Failures",
        "",
    ]
    if results["failures"]:
        lines += [f"- {f['scenario']} {f['run_id']} {f['case']}: {f['detail']}"
                  for f in results["failures"]]
    else:
        lines.append("None.")
    if results["commentaries"]:
        lines += [
            "",
            "## Commentary to read by hand",
            "",
            "Does it claim more than the tables show?",
            "",
        ]
        lines += [
            f"- {c['scenario']} {c['run_id']}: "
            + (" ".join(c["text"].split()) if c["text"]
               else "(no commentary found)")
            for c in results["commentaries"]
        ]
    if results["hand_check"]:
        lines += [
            "",
            "## To check by hand",
            "",
            "Whether each brief says the US data is unavailable:",
        ]
        lines += [f"- {h['scenario']}: {h['brief']}"
                  for h in results["hand_check"]]
    return "\n".join(lines) + "\n"


def _make_client():
    load_dotenv(brief.ENV_PATH)
    return anthropic.Anthropic()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def main(argv=None, client_factory=_make_client, ask=input,
         out_root=EVAL_RUNS, clock=_utc_now, git=git_info) -> int:
    parser = argparse.ArgumentParser(description="Rates brief evaluation.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="make live runs")
    run.add_argument("--scenarios", help="e.g. S1,S3 (default: all)")
    run.add_argument("--repeats", type=int,
                     help="override every scenario's repeats")
    grade = commands.add_parser("grade", help="grade a batch")
    grade.add_argument("--batch", help="batch id (default: the latest)")
    args = parser.parse_args(argv)
    if args.command == "grade":
        return _grade_command(args.batch, out_root)
    try:
        selection = select(args.scenarios, args.repeats)
    except ValueError as exc:
        parser.error(str(exc))
    print(plan_text(selection))
    info = git()
    if info["dirty"]:
        print("Warning: the repo has uncommitted changes; these results "
              "will not match any commit.", file=sys.stderr)
    if ask("Run this batch? [y/N] ").strip().lower() != "y":
        print("Cancelled.")
        return 1
    batch_dir = run_batch(selection, client_factory(), out_root, clock,
                          lambda: info)
    print(f"Batch: {batch_dir}")
    return 0


def _grade_command(batch_id: str | None, out_root: Path) -> int:
    batch_dir = out_root / batch_id if batch_id else latest_batch(out_root)
    results = grade_batch(batch_dir)
    text = results_markdown(results)
    (batch_dir / "results.md").write_text(text)
    (batch_dir / "results.json").write_text(json.dumps(results, indent=2))
    print(text)
    print(f"Written: {batch_dir / 'results.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
