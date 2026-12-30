"""Trajectory tests, including a two-step run against the unmodified official tracker."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from experiment import ROOT
from experiment.analyze import load_step
from experiment.evaluate import official, run_one
from experiment.trajectory import StepMetrics, zone_comfort


class FullPower:
    def __init__(self, metadata, spec):
        self.action = {key: np.ones(item.shape, dtype=item.dtype) for key, item in spec.items()}

    def get_action(self, obs):
        return self.action


def read(folder, name):
    with (folder / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class TrajectoryTests(unittest.TestCase):
    def test_step_reuse_and_invalidation(self):
        capture = StepMetrics()
        def reward():
            capture.write_reward_info("info", 1)
            capture.write_reward_response("reward", 1)
            return "info", "reward"

        means = Mock(side_effect=[{"a": 1}, {"a": 2}, {"a": 3}, {"a": 4}])
        building = SimpleNamespace(temp=object(), get_zone_average_temps=means)
        sim = SimpleNamespace(building=building, current_timestamp=0)
        compute = Mock(side_effect=reward)
        env = SimpleNamespace(building=SimpleNamespace(simulator=sim),
                              metrics_writer=None, get_reward_info_and_response=compute)
        with capture.collect(env):
            building.get_zone_average_temps()["a"] = 99
            self.assertEqual(building.get_zone_average_temps()["a"], 1)
            building.temp = object()
            self.assertEqual(building.get_zone_average_temps()["a"], 2)
            sim.current_timestamp += 1
            self.assertEqual(building.get_zone_average_temps()["a"], 3)
            self.assertEqual(env.get_reward_info_and_response(), ("info", "reward"))
            self.assertEqual(env.get_reward_info_and_response(), ("info", "reward"))
        compute.assert_called_once()
        self.assertIs(env.get_reward_info_and_response, compute)
        self.assertIs(building.get_zone_average_temps, means)
        with StepMetrics().collect(env):
            self.assertEqual(building.get_zone_average_temps()["a"], 4)

    def test_occupied_and_empty_zone(self):
        self.assertEqual(zone_comfort(294, 294, 297, 2, 5)["violation_minutes"], 0)
        hot = zone_comfort(299, 294, 297, 2, 5)
        self.assertEqual(hot["violation_person_minutes"], 10)
        self.assertEqual(hot["violation_degree_minutes"], 10)
        cold = zone_comfort(293, 294, 297, 0, 5)
        self.assertEqual(cold["occupied_violation_minutes"], 0)
        self.assertEqual(cold["violation_minutes"], 5)

    def test_real_trajectory(self):
        scenario = ROOT / "scenarios/examples/seed_100000/atlanta_1"
        with TemporaryDirectory() as tmp:
            run_one(scenario, Path(tmp), "full_power", FullPower, 2)
            folder = Path(tmp) / "full_power"
            transitions = read(folder, "transitions")
            observations, actions = read(folder, "observations"), read(folder, "actions")
            schema = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(len(observations), 3)
            self.assertEqual(len(actions), 2)
            self.assertEqual(len(transitions), 2)
            joined = load_step(folder, 1)
            self.assertEqual(joined["observation"], load_step(folder, 0)["next_observation"])
            self.assertEqual(len(joined["native_action"]), 91)
            self.assertEqual(len(joined["zones"]), 34)
            self.assertEqual(len(joined["vavs"]), 34)
            self.assertEqual(len(joined["ahus"]), 5)
            self.assertEqual(joined["transition"]["reward"], float(transitions[1]["reward"]))
            self.assertGreater(summary["avg_policy_ms"], 0.)
            self.assertIn("2023-01-22", schema["non_work_dates"])
            self.assertGreater(joined["transition"]["policy_ms"], 0.)
            with self.assertRaises(ValueError):
                load_step(folder, 2)
            self.assertEqual(len(read(folder, "zones")), 68)
            self.assertEqual(len(read(folder, "zone_summary")), 34)
            self.assertEqual(len(read(folder, "vavs")), 68)
            self.assertEqual(len(read(folder, "ahus")), 10)
            self.assertGreater(summary["electricity_kwh"], 0)
            self.assertGreater(summary["natural_gas_kwh"], 0)
            self.assertAlmostEqual(summary["total_energy_kwh"],
                                   sum(float(t["total_energy_kwh"]) for t in transitions))
            self.assertTrue(list((folder / "policy_source").glob("*.py")))
            for file in ("timeseries", "reward_components", "ahu_log"):
                self.assertEqual([r["step"] for r in read(folder, file)], ["0", "1"])

            env = official.load_hybrid_environment(scenario / "config.gin")
            env.metrics_path = None
            env._occupancy_normalization_constant = 125.0
            tracker = official.SimulationTracker(env, capture_snapshots=False)
            tracker.reset()
            action = FullPower(None, env.action_spec()).action
            def vector(index):
                return np.array([observations[index][k] for k in schema["observation"]], np.float32)
            np.testing.assert_array_equal(vector(0), tracker.last_obs)
            for i, row in enumerate(transitions):
                self.assertEqual(row["obs_id"], observations[i]["obs_id"])
                self.assertEqual(row["next_obs_id"], observations[i+1]["obs_id"])
                for key, values in action.items():
                    np.testing.assert_array_equal([float(actions[i][k]) for k in schema[key]], values)
                obs, reward, *_ = tracker.step(action)
                np.testing.assert_array_equal(vector(i+1), obs)
                self.assertAlmostEqual(float(row["reward"]), reward)
                self.assertEqual(float(row["duration_s"]), 300)
                self.assertAlmostEqual(float(row["electricity_kwh"]), float(row["electricity_w"])/12000)
