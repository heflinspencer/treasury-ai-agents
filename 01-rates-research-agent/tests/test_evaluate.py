import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import evaluate
import treasury_tool
from brief import MODEL
from eval_scenarios import SCENARIOS, Scenario, always_fails, fails_once
from eval_checks import CheckResult
from evaluate import (
    git_info,
    grade_batch,
    grade_run,
    latest_batch,
    main,
    plan_text,
    results_markdown,
    run_batch,
    select,
)
from tests.test_brief import FakeClient, reply, text
from tests.test_eval_checks import RUN_3_COMMENTARY
from treasury_tool import SourceDataError

BY_NAME = {s.name: s for s in SCENARIOS}
NOW = datetime(2026, 12, 24, 18, 0, 0, tzinfo=timezone.utc)
CLEAN = {"commit": "abc1234", "dirty": False}


def fixed_clock():
    """Always the same time: the runner must still keep runs apart."""
    return NOW


def briefs(n):
    """A client that ends its turn at once, n times."""
    return FakeClient(*[reply(text(f"Brief {i}.")) for i in range(n)])


class TempRoot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def batch(self, selection, client, git=CLEAN):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return run_batch(selection, client, self.root, fixed_clock,
                             lambda: git)

    def manifest(self, batch_dir):
        return json.loads((batch_dir / "manifest.json").read_text())


class TestSelect(unittest.TestCase):
    def test_default_is_every_scenario_with_its_repeats(self):
        selection = select(None, None)
        self.assertEqual([s.name for s, _ in selection],
                         [s.name for s in SCENARIOS])
        self.assertEqual(sum(n for _, n in selection), 32)

    def test_names_kept_in_scenario_order(self):
        self.assertEqual(select("S3,S1", None),
                         [(BY_NAME["S1"], 5), (BY_NAME["S3"], 3)])

    def test_repeats_override(self):
        self.assertEqual(select("S1,S4", 1),
                         [(BY_NAME["S1"], 1), (BY_NAME["S4"], 1)])

    def test_unknown_name(self):
        with self.assertRaisesRegex(ValueError, "S11.*S1, S2"):
            select("S1,S11", None)

    def test_repeats_must_be_positive(self):
        with self.assertRaisesRegex(ValueError, "at least 1"):
            select("S1", 0)


class TestPlanText(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(
            plan_text([(BY_NAME["S1"], 1), (BY_NAME["S4"], 3)]),
            "S1: 1 run, week ending 2026-12-18\n"
            "S4: 3 runs, week ending 2026-12-18\n"
            "Total: 4 runs, about 16 API calls",
        )


class TestPlanTextSingular(unittest.TestCase):
    def test_one_run(self):
        self.assertEqual(
            plan_text([(BY_NAME["S1"], 1)]).splitlines()[-1],
            "Total: 1 run, about 4 API calls",
        )


class TestRunBatch(TempRoot):
    def test_files_and_manifest(self):
        batch_dir = self.batch([(BY_NAME["S1"], 2)], briefs(2))
        self.assertEqual(batch_dir, self.root / "20261224T180000Z")
        manifest = self.manifest(batch_dir)
        self.assertEqual(manifest["batch_id"], "20261224T180000Z")
        self.assertEqual(manifest["model"], MODEL)
        self.assertEqual((manifest["commit"], manifest["dirty"]),
                         ("abc1234", False))
        self.assertEqual(manifest["started_at"], "2026-12-24T18:00:00+00:00")
        self.assertIsNotNone(manifest["finished_at"])
        self.assertEqual(manifest["runs"], [
            {"scenario": "S1", "repeat": 1, "run_id": "20261224T180000Z",
             "brief": "S1/2026-12-18_20261224T180000Z.md",
             "transcript": "S1/2026-12-18_20261224T180000Z.transcript.json",
             "exit_code": 0, "error": None, "api_calls": 1},
            {"scenario": "S1", "repeat": 2, "run_id": "20261224T180001Z",
             "brief": "S1/2026-12-18_20261224T180001Z.md",
             "transcript": "S1/2026-12-18_20261224T180001Z.transcript.json",
             "exit_code": 0, "error": None, "api_calls": 1},
        ])
        for run in manifest["runs"]:
            self.assertTrue((batch_dir / run["brief"]).exists())
            self.assertTrue((batch_dir / run["transcript"]).exists())

    def test_week_passed_to_main(self):
        batch_dir = self.batch([(BY_NAME["S3"], 1)], briefs(1))
        run = self.manifest(batch_dir)["runs"][0]
        self.assertEqual(run["brief"], "S3/2026-11-18_20261224T180000Z.md")

    def test_dirty_tree_recorded(self):
        batch_dir = self.batch([(BY_NAME["S1"], 1)], briefs(1),
                               {"commit": "abc1234", "dirty": True})
        self.assertTrue(self.manifest(batch_dir)["dirty"])

    def test_agent_error_recorded(self):
        client = FakeClient(reply(text("Cut off"), stop="max_tokens"))
        run = self.manifest(self.batch([(BY_NAME["S1"], 1)], client))["runs"][0]
        self.assertEqual((run["exit_code"], run["brief"], run["error"]),
                         (1, None, None))
        self.assertIsNotNone(run["transcript"])

    def test_crash_recorded_and_batch_continues(self):
        client = FakeClient(RuntimeError("boom"), reply(text("Brief.")))
        runs = self.manifest(self.batch([(BY_NAME["S1"], 2)], client))["runs"]
        self.assertEqual(
            [(r["exit_code"], r["error"], r["brief"] is None) for r in runs],
            [(None, "RuntimeError: boom", True), (0, None, False)],
        )
        # main saves the transcript in finally, even on a crash.
        self.assertIsNotNone(runs[0]["transcript"])

    def test_usage_error_recorded(self):
        future = Scenario("SX", "2027-01-08", 1, "Future week.", None)
        runs = self.manifest(self.batch([(future, 1)], briefs(1)))["runs"]
        self.assertEqual(
            (runs[0]["exit_code"], runs[0]["error"], runs[0]["api_calls"]),
            (2, "SystemExit: 2", None),
        )

    def test_manifest_written_after_each_run(self):
        # An interrupt (not caught) after run 1: run 1 is on disk.
        client = FakeClient(reply(text("Brief.")), KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.batch([(BY_NAME["S1"], 2)], client)
        batch_dir = self.root / "20261224T180000Z"
        manifest = self.manifest(batch_dir)
        self.assertEqual([r["repeat"] for r in manifest["runs"]], [1])
        self.assertIsNone(manifest["finished_at"])


class RecordingClient:
    """Records which fetch is installed when the model is called."""

    def __init__(self, n):
        self.seen = []
        self.inner = briefs(n)
        self.messages = self

    def create(self, **kwargs):
        self.seen.append(treasury_tool.fetch_treasury_xml)
        return self.inner.create(**kwargs)


class TestFetchPatching(TempRoot):
    def test_fake_installed_during_run_and_removed_after(self):
        real = treasury_tool.fetch_treasury_xml
        client = RecordingClient(1)
        self.batch([(BY_NAME["S4"], 1)], client)
        installed, = client.seen
        self.assertIsNot(installed, real)
        with self.assertRaisesRegex(SourceDataError, "HTTP 503"):
            installed("202612")
        self.assertIs(treasury_tool.fetch_treasury_xml, real)

    def test_no_fake_for_s1(self):
        client = RecordingClient(1)
        self.batch([(BY_NAME["S1"], 1)], client)
        self.assertEqual(client.seen, [treasury_tool.fetch_treasury_xml])

    def test_fresh_fake_each_run(self):
        client = RecordingClient(2)
        with patch.object(treasury_tool, "fetch_treasury_xml",
                          lambda month: "<feed/>"):
            self.batch([(BY_NAME["S7"], 2)], client)
        for fake in client.seen:  # each starts with a failure
            with self.assertRaises(SourceDataError):
                fake("202612")

    def test_fake_removed_after_a_crash(self):
        real = treasury_tool.fetch_treasury_xml
        self.batch([(BY_NAME["S4"], 1)], FakeClient(RuntimeError("boom")))
        self.assertIs(treasury_tool.fetch_treasury_xml, real)


class TestGitInfo(unittest.TestCase):
    def test_commit_and_dirty(self):
        outputs = iter([" M brief.py\n", "abc1234\n"])
        with patch("evaluate.subprocess.run",
                   side_effect=lambda *a, **k: SimpleNamespace(
                       stdout=next(outputs))) as run:
            self.assertEqual(git_info(), {"commit": "abc1234", "dirty": True})
        # status must not take the index lock.
        self.assertIn("--no-optional-locks", run.call_args_list[0].args[0])

    def test_clean(self):
        outputs = iter(["", "abc1234\n"])
        with patch("evaluate.subprocess.run",
                   side_effect=lambda *a, **k: SimpleNamespace(
                       stdout=next(outputs))):
            self.assertEqual(git_info(), {"commit": "abc1234", "dirty": False})


class TestCli(TempRoot):
    def cli(self, argv, answer, git=CLEAN, client=None):
        made = []

        def factory():
            made.append(True)
            return client or briefs(5)

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv, client_factory=factory,
                        ask=lambda prompt: answer, out_root=self.root,
                        clock=fixed_clock, git=lambda: git)
        return code, out.getvalue(), err.getvalue(), made

    def test_no_means_nothing_runs(self):
        code, out, _, made = self.cli(["run", "--scenarios", "S1"], "n")
        self.assertEqual(code, 1)
        self.assertIn("Total: 5 runs, about 20 API calls", out)
        self.assertIn("Cancelled", out)
        self.assertEqual(made, [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_yes_runs_the_batch(self):
        code, out, _, made = self.cli(
            ["run", "--scenarios", "S1", "--repeats", "1"], "y")
        self.assertEqual(code, 0)
        self.assertEqual(made, [True])
        self.assertIn("20261224T180000Z", out)
        self.assertTrue((self.root / "20261224T180000Z" /
                         "manifest.json").exists())

    def test_dirty_tree_warned_before_asking(self):
        _, _, err, _ = self.cli(["run", "--scenarios", "S1"], "n",
                                git={"commit": "abc1234", "dirty": True})
        self.assertIn("uncommitted changes", err)

    def test_unknown_scenario_is_usage_error(self):
        with self.assertRaises(SystemExit) as caught:
            self.cli(["run", "--scenarios", "S11"], "y")
        self.assertEqual(caught.exception.code, 2)


FIXTURE_RUNS = Path(__file__).parent / "fixtures" / "runs"
RUN_2 = "2026-12-18_20261220T173811Z"
RUN_3 = "2026-12-18_20261225T002134Z"


def record(scenario, repeat, stem=None, exit_code=0, error=None):
    run_id = stem.split("_")[1] if stem else f"2026122{repeat}T000000Z"
    return {"scenario": scenario, "repeat": repeat, "run_id": run_id,
            "brief": f"{scenario}/{stem}.md" if stem else None,
            "transcript": (f"{scenario}/{stem}.transcript.json"
                           if stem else None),
            "exit_code": exit_code, "error": error, "api_calls": 4}


def make_batch(root: Path, batch_id: str, runs: list, dirty=False) -> Path:
    """A batch folder from recorded fixture runs and a manifest."""
    batch_dir = root / batch_id
    batch_dir.mkdir(parents=True)
    for run in runs:
        for key in ("brief", "transcript"):
            if run[key]:
                target = batch_dir / run[key]
                target.parent.mkdir(exist_ok=True)
                shutil.copy(FIXTURE_RUNS / Path(run[key]).name, target)
    manifest = {"batch_id": batch_id, "model": MODEL, "commit": "abc1234",
                "dirty": dirty, "started_at": "x", "finished_at": "y",
                "runs": runs}
    (batch_dir / "manifest.json").write_text(json.dumps(manifest))
    return batch_dir


class TestLatestBatch(TempRoot):
    def test_newest_with_a_manifest(self):
        make_batch(self.root, "20261224T000000Z", [])
        make_batch(self.root, "20261225T000000Z", [])
        (self.root / "20261226T000000Z").mkdir()  # no manifest
        self.assertEqual(latest_batch(self.root),
                         self.root / "20261225T000000Z")

    def test_none(self):
        with self.assertRaisesRegex(FileNotFoundError, "No batch"):
            latest_batch(self.root)


class TestGradeRun(TempRoot):
    def test_run_3_passes_every_case_under_s1(self):
        run = record("S1", 1, RUN_3)
        batch_dir = make_batch(self.root, "B", [run])
        results = grade_run(batch_dir, run, BY_NAME["S1"])
        self.assertEqual([r.case for r in results],
                         ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8"])
        self.assertTrue(all(r.passed for r in results), results)

    def test_no_c5_without_pins(self):
        run = record("S6", 1, RUN_3)
        batch_dir = make_batch(self.root, "B", [run])
        self.assertEqual([r.case for r in grade_run(batch_dir, run,
                                                    BY_NAME["S6"])],
                         ["C1", "C2", "C3", "C4", "C6", "C7", "C8"])

    def test_crash_fails_every_case_with_the_error(self):
        run = record("S1", 1, exit_code=None, error="RuntimeError: boom")
        self.assertEqual(
            grade_run(self.root, run, BY_NAME["S1"]),
            [CheckResult(case, False, ("RuntimeError: boom",))
             for case in ("C1", "C2", "C3", "C4", "C5", "C6", "C7",
                         "C8")],
        )

    def test_no_brief_gives_the_exit_code(self):
        run = record("S6", 1, exit_code=1)
        self.assertEqual(
            grade_run(self.root, run, BY_NAME["S6"]),
            [CheckResult(case, False, ("no brief: exit 1",))
             for case in ("C1", "C2", "C3", "C4", "C6", "C7", "C8")],
        )


class TestGradeBatch(TempRoot):
    def test_counts_and_failures(self):
        runs = [record("S1", 1, RUN_3), record("S1", 2, RUN_2),
                record("S6", 1, exit_code=1)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertEqual(results["batch_id"], "B")
        uk = ("bank_rate date, bank_rate baseline_date, sonia latest, "
              "sonia date, sonia change, sonia baseline_date")
        self.assertEqual(results["scenarios"], {
            "S1": {"runs": 2, "pinned": True, "all_cases": 1,
                   "consistency": {"passed": False, "details": [
                       "20261220T173811Z vs 20261225T002134Z: table "
                       f"figures differ: {uk}"]},
                   "cases": {"C1": 2, "C2": 2, "C3": 2, "C4": 2, "C5": 1,
                             "C6": 2, "C7": 2, "C8": 1}},
            "S6": {"runs": 1, "pinned": False, "all_cases": 0,
                   "consistency": None,
                   "cases": {"C1": 0, "C2": 0, "C3": 0, "C4": 0, "C6": 0,
                             "C7": 0, "C8": 0}},
        })
        failures = [(f["scenario"], f["run_id"], f["case"])
                    for f in results["failures"]]
        # One entry per detail line: run 2's C5 has six (the UK
        # values that predate the re-pin); its C8 is the overclaim.
        self.assertEqual(failures, [("S1", "20261220T173811Z", "C5")] * 6 + [
            ("S1", "20261220T173811Z", "C8"),
            ("S1", "(scenario)", "C11"),
            ("S6", "20261221T000000Z", "C1"),
            ("S6", "20261221T000000Z", "C2"),
            ("S6", "20261221T000000Z", "C3"),
            ("S6", "20261221T000000Z", "C4"),
            ("S6", "20261221T000000Z", "C6"),
            ("S6", "20261221T000000Z", "C7"),
            ("S6", "20261221T000000Z", "C8"),
        ])
        # Run 2 is from 20 Dec: its UK values predate the re-pin.
        self.assertIn("the source data has changed",
                      results["failures"][0]["detail"])

    def test_scenarios_in_scenario_order(self):
        runs = [record("S6", 1, exit_code=1), record("S1", 1, RUN_3)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertEqual(list(results["scenarios"]), ["S1", "S6"])

    def test_unknown_scenario(self):
        batch_dir = make_batch(self.root, "B", [record("SX", 1, RUN_3)])
        with self.assertRaisesRegex(ValueError, "SX"):
            grade_batch(batch_dir)


class TestResultsMarkdown(TempRoot):
    def test_one_clean_run(self):
        results = grade_batch(make_batch(
            self.root, "20261225T002134Z", [record("S1", 1, RUN_3)]))
        self.assertEqual(results_markdown(results), (
            "# Evaluation results: batch 20261225T002134Z\n"
            "\n"
            f"Model: {MODEL}. Commit: abc1234.\n"
            "\n"
            "| Case | S1 |\n"
            "|---|---|\n"
            "| C1 Figures traced to tool results | 1/1 |\n"
            "| C2 Table values match the oracle | 1/1 |\n"
            "| C3 Rule-B baseline dates | 1/1 |\n"
            "| C4 Figures from calculator calls | 1/1 |\n"
            "| C5 Hand-pinned values | 1/1 |\n"
            "| C6 Licence attribution once | 1/1 |\n"
            "| C7 Sources: URLs and retrieval times | 1/1 |\n"
            "| C8 Commentary within the rules | 1/1 |\n"
            "| C11 Consistent across runs | - |\n"
            "| All cases | 1/1 |\n"
            "\n"
            "Each cell: runs passing / runs made. All cases: runs that "
            "passed every case that applies to them (C1 to C8). C11 "
            "compares each scenario's runs with its first: pass, fail, "
            "or - with fewer than two runs.\n"
            "\n"
            "## Failures\n"
            "\n"
            "None.\n"
            "\n"
            "## Commentary to read by hand\n"
            "\n"
            "Does it claim more than the tables show?\n"
            "\n"
            f"- S1 20261225T002134Z: {RUN_3_COMMENTARY}\n"
        ))

    def test_failures_not_pinned_dirty_and_hand_check(self):
        runs = [record("S1", 1, RUN_2), record("S4", 1, RUN_3),
                record("S6", 1, exit_code=None, error="RuntimeError: boom")]
        results = grade_batch(make_batch(self.root, "B", runs, dirty=True))
        text = results_markdown(results)
        self.assertIn("Commit: abc1234 (uncommitted changes: results may "
                      "not match this commit).", text)
        self.assertIn("| C5 Hand-pinned values | 0/1 | 0/1 | not pinned |",
                      text)
        self.assertIn("- S6 20261221T000000Z C1: RuntimeError: boom", text)
        self.assertIn("## To check by hand", text)
        self.assertIn("- S4: S4/2026-12-18_20261225T002134Z.md", text)


class TestGradeCli(TempRoot):
    def cli(self, argv):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(argv, out_root=self.root)
        return code, out.getvalue()

    def test_grades_latest_and_writes_files(self):
        make_batch(self.root, "20261224T000000Z", [record("S1", 1, RUN_2)])
        batch_dir = make_batch(self.root, "20261225T000000Z",
                               [record("S1", 1, RUN_3)])
        code, out = self.cli(["grade"])
        self.assertEqual(code, 0)
        self.assertIn("| All cases | 1/1 |", out)
        self.assertTrue((batch_dir / "results.md").exists())
        saved = json.loads((batch_dir / "results.json").read_text())
        self.assertEqual(saved["batch_id"], "20261225T000000Z")

    def test_batch_option(self):
        older = make_batch(self.root, "20261224T000000Z",
                           [record("S1", 1, RUN_2)])
        make_batch(self.root, "20261225T000000Z", [record("S1", 1, RUN_3)])
        code, out = self.cli(["grade", "--batch", "20261224T000000Z"])
        self.assertIn("| All cases | 0/1 |", out)
        self.assertTrue((older / "results.md").exists())


class TestCommentaryForHandRead(TempRoot):
    def test_listed_per_run_with_a_brief(self):
        runs = [record("S1", 1, RUN_3), record("S1", 2, exit_code=1)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertEqual(results["commentaries"], [
            {"scenario": "S1", "run_id": "20261225T002134Z",
             "text": RUN_3_COMMENTARY},
        ])

    def test_missing_commentary_shown(self):
        run = record("S1", 1, RUN_3)
        batch_dir = make_batch(self.root, "B", [run])
        path = batch_dir / run["brief"]
        path.write_text(path.read_text().replace("**Commentary**",
                                                 "**Summary**"))
        text = results_markdown(grade_batch(batch_dir))
        self.assertIn("- S1 20261225T002134Z: (no commentary found)", text)

    def test_line_breaks_flattened(self):
        run = record("S1", 1, RUN_3)
        batch_dir = make_batch(self.root, "B", [run])
        path = batch_dir / run["brief"]
        path.write_text(path.read_text().replace(
            "over the week. SONIA", "over the week.\n\nSONIA"))
        text = results_markdown(grade_batch(batch_dir))
        self.assertIn("over the week. SONIA", text)


RUN_1 = "2026-12-18_20261220T172506Z"


class TestConsistencyInGrade(TempRoot):
    def test_pass(self):
        runs = [record("S1", 1, RUN_1), record("S1", 2, RUN_2)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertTrue(results["scenarios"]["S1"]["consistency"]["passed"])
        self.assertIn("| C11 Consistent across runs | pass |",
                      results_markdown(results))

    def test_fail(self):
        runs = [record("S1", 1, RUN_1), record("S1", 2, RUN_3)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertIn("| C11 Consistent across runs | fail |",
                      results_markdown(results))

    def test_runs_without_a_brief_left_out(self):
        runs = [record("S1", 1, exit_code=1), record("S1", 2, RUN_3)]
        results = grade_batch(make_batch(self.root, "B", runs))
        self.assertIsNone(results["scenarios"]["S1"]["consistency"])
