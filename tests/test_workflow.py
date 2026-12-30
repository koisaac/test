"""Check scenario references and evaluation output layout without running the solver."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiment import ROOT
from experiment.analyze import summarize


class WorkflowTests(unittest.TestCase):
    def test_example_references(self):
        folder = ROOT / "scenarios/examples/seed_100000/atlanta_1"
        gin = (folder / "config.gin").read_text(encoding="utf-8")
        for key in ("floor_plan_filepath", "zone_map_filepath", "weather_csv_path"):
            value = next(line.split(" = ", 1)[1] for line in gin.splitlines()
                         if line.startswith(key + " = "))
            self.assertTrue(Path(json.loads(value)).is_file(), key)

    def test_summary_keeps_runs_separate(self):
        with TemporaryDirectory() as tmp:
            results = Path(tmp) / "results"
            output = Path(tmp) / "analysis/comparison.csv"
            for run in ("run1", "run2"):
                for policy in ("example", "pid"):
                    folder = results / run / "seed_100062" / "atlanta_1" / policy
                    folder.mkdir(parents=True)
                    (folder / "summary.json").write_text(
                        json.dumps(dict(policy=policy, total_steps=12, avg_reward=0.25)),
                        encoding="utf-8",
                    )
            self.assertEqual(summarize(results, output), 4)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len({(r["run"], r["policy"]) for r in rows}), 4)
            self.assertTrue(all(r["avg_reward"] == "0.25" for r in rows))
