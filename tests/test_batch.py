"""Integration checks for step boundaries, recovery and batch isolation."""

import csv
import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiment import ROOT, batch, checkpoint, snapshot_files
from experiment.analyze import load_step
from experiment.evaluate import policy_class, run_one


def records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [{k: v for k, v in row.items() if k != "policy_ms"}
                for row in csv.DictReader(stream)]


class BatchTests(unittest.TestCase):
    def test_publish_while_previous_checkpoint_is_open(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = folder / "checkpoint.bin"
            original.write_bytes(b'{"step":9}\n')
            self.assertEqual(snapshot_files.saved_steps(folder), 9)
            staged = folder / "checkpoint.tmp"
            with original.open("rb") as reader:
                staged.write_bytes(b'{"step":10}\n')
                latest = snapshot_files.publish(staged, 10)
                self.assertEqual(reader.readline(), b'{"step":9}\n')
                self.assertEqual(snapshot_files.latest(folder), latest)
                self.assertEqual(snapshot_files.saved_steps(folder), 10)
                if os.name == "nt":
                    self.assertTrue(original.exists())
            staged.write_bytes(b'{"step":11}\n')
            current = snapshot_files.publish(staged, 11)
            self.assertEqual(list(snapshot_files.snapshots(folder)), [current])

    def test_transient_and_persistent_locks(self):
        with TemporaryDirectory() as tmp, patch.object(snapshot_files, "sleep") as wait:
            folder = Path(tmp)
            staged = folder / "checkpoint.tmp"
            staged.write_bytes(b'{"step":10}\n')
            replace = Path.replace
            attempts = []

            def transient(path, target):
                attempts.append(target)
                if len(attempts) < 3:
                    raise PermissionError("locked")
                return replace(path, target)

            with patch.object(Path, "replace", transient):
                previous = snapshot_files.publish(staged, 10)
            self.assertEqual(wait.call_count, 2)
            staged.write_bytes(b'{"step":11}\n')
            with patch.object(Path, "replace", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    snapshot_files.publish(staged, 11)
            self.assertEqual(snapshot_files.latest(folder), previous)
            self.assertEqual(snapshot_files.saved_steps(folder), 10)
            self.assertEqual(staged.read_bytes(), b'{"step":11}\n')

    def test_all_weather_files(self):
        targets = batch.scenarios(ROOT / "scenarios/seed_100425")
        climates = ("atlanta", "denver", "fairbanks", "minneapolis", "phoenix", "singapore")
        self.assertEqual([p.name for p in targets],
                         [f"{city}_{period}" for period in range(1, 9) for city in climates])
        self.assertEqual(set(targets.values()), {8640})
        self.assertEqual(len(batch.signature(targets, policy_class("eco_pi"))["scenarios"]), 48)

    def test_plan_guard_and_lock(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with batch.exclusive_run(root):
                with self.assertRaises(ValueError), batch.exclusive_run(root):
                    self.fail("second writer acquired the lock")
                batch.check_plan(root, {"v": 1})
            with batch.exclusive_run(root):
                batch.check_plan(root, {"v": 1})
                with self.assertRaises(ValueError):
                    batch.check_plan(root, {"v": 2})

    def test_budget_crosses_scenarios(self):
        folders = list(batch.scenarios(ROOT / "scenarios/seed_100425"))[:7]
        targets = dict.fromkeys(folders, 3)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            name, cls = "eco_pi", policy_class("eco_pi")
            # Older batches recorded climates alphabetically, with all periods together.
            batch.check_plan(root, batch.signature(dict(sorted(targets.items())), cls))
            complete = root / folders[0].name / name
            complete.mkdir(parents=True)
            (complete / "summary.json").write_text('{"total_steps":3}')
            with patch.object(batch, "run_scenario", side_effect=[3, 1]) as run:
                batch.run_batch(root, targets, name, cls, budget=4, workers=1)
            self.assertEqual([(call.args[0], call.args[5]) for call in run.call_args_list],
                             [(folders[1], 4), (folders[2], 1)])

    def test_parallel_period_barrier_and_resume_budget(self):
        source = ROOT / "scenarios/seed_100425"
        targets = {source / k: 24 for k in ("denver_2", "denver_1", "atlanta_1")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cls = policy_class("eco_pi")
            batch.check_plan(root, batch.signature(targets, cls))
            dst = root / "atlanta_1" / "eco_pi"
            dst.mkdir(parents=True)
            (dst / "checkpoint-000000000012.bin").touch()
            barrier = threading.Barrier(2, timeout=5)
            completed = {}

            def job(folder, output, name, policy, steps, budget, interval):
                if folder.name.endswith("_1"):
                    barrier.wait()
                else:
                    self.assertEqual(set(completed), {"atlanta_1", "denver_1"})
                completed[folder.name] = budget

            with patch.object(batch, "ProcessPoolExecutor",
                              side_effect=lambda **kw: ThreadPoolExecutor(kw["max_workers"])), \
                    patch.object(batch, "_run_worker", job):
                batch.run_batch(root, targets, "eco_pi", cls, budget=39)
            self.assertEqual(completed, {"atlanta_1": 39, "denver_1": 27, "denver_2": 3})

    def test_async_failure_keeps_previous_checkpoint(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            previous = folder / "checkpoint-000000000012.bin"
            previous.write_bytes(b"previous")
            with patch.object(checkpoint, "publish", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    with checkpoint.CheckpointWriter() as writer:
                        writer.submit(folder, {"step": 24}, b"new", None)
            self.assertEqual(snapshot_files.latest(folder), previous)
            self.assertEqual(previous.read_bytes(), b"previous")

    def test_recover_partial_write_and_skip_complete(self):
        scenario = ROOT / "scenarios/examples/seed_100000/atlanta_1_recovery"
        name = "eco_pi"
        cls = policy_class(name)
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "batch"
            dst = root / scenario.name / name
            targets = {scenario: 25}
            append = checkpoint.append_history
            commits = []
            commit = checkpoint.commit

            def interrupt(history, tracker):
                append(history, tracker)
                if len(tracker.rewards) == 23:
                    raise KeyboardInterrupt

            def record(path, history, tracker, *args):
                commit(path, history, tracker, *args)
                commits.append(len(tracker.rewards))

            with patch.object(checkpoint, "commit", record):
                with patch.object(checkpoint, "append_history", interrupt), self.assertRaises(KeyboardInterrupt):
                    batch.run_batch(root, targets, name, cls)
                self.assertFalse((dst / "summary.json").exists())
                self.assertEqual(checkpoint.read_header(snapshot_files.latest(dst))["step"], 12)
                self.assertEqual(len(records(dst / "transitions.csv")), 23)
                batch.run_batch(root, targets, name, cls)
            self.assertEqual(commits, [12, 24, 25])
            with patch.object(batch, "run_scenario") as run:
                batch.run_batch(root, targets, name, cls)
                run.assert_not_called()

            self.assertIsNone(snapshot_files.latest(dst))
            self.assertEqual(json.loads((dst / "summary.json").read_text())["total_steps"], 25)
            self.assertEqual(load_step(dst, 11)["next_observation"], load_step(dst, 12)["observation"])
            with patch("experiment.evaluate.accelerate_zone_means"):
                run_one(scenario, Path(tmp), name, cls, 25)
            for path in dst.glob("*.csv"):
                with self.subTest(table=path.name):
                    self.assertTrue(records(path) == records(Path(tmp) / name / path.name))
