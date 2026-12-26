"""Run the evaluation scenarios (and, later, grade them).

    python evaluate.py run [--scenarios S1,S3] [--repeats N]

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
    args = parser.parse_args(argv)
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


if __name__ == "__main__":
    sys.exit(main())
