"""Policy registration, action parity and persistence of the fitted zone gains."""

import math
import pickle
import unittest
from collections import deque
from types import SimpleNamespace

import numpy as np

from experiment.evaluate import policy_class
from policies.online_critical_pi import OnlineCriticalPI


def controller(cls):
    fields = ["hod_sin_000", "hod_cos_000", "dow_sin_000", "dow_cos_000",
              "ahs_ahu_1_outside_air_temperature_sensor", "VAV_1_zone_air_temperature_sensor"]
    meta = dict(observation_field_names=fields, morning_start_hour=6, evening_start_hour=19,
                comfort_temp_window=(294., 297.), eco_temp_window=(289., 298.),
                ahu_zone_assignments={"ahu_1": ["room_1"]},
                zone_action_indices={"VAV_1": {"supply_air_damper_percentage_command": 5,
                                                "reheat_valve_percentage_command": 6}},
                temp_indices=[0], pressure_indices=[1, 4], recirculation_indices=[2],
                water_indices=[3], n_discrete_action=2, n_continuous_action=7,
                observation_normalization_metadata={
                    "zone_air_temperature_sensor": dict(sample_mean=295., sample_std=5.)})
    spec = {"continuous_action": SimpleNamespace(low=-1., high=1.),
            "discrete_action": SimpleNamespace(low=0, high=1)}
    return cls(meta, spec)


def observation(hour, day=0, temperature=293.):
    h, d = hour * math.tau / 24, day * math.tau / 7
    return np.array([math.sin(h), math.cos(h), math.sin(d), math.cos(d), 278.,
                     (temperature - 295.) / 5], dtype=np.float32)


class OnlineCriticalTests(unittest.TestCase):
    def test_logging_preserves_supplied_actions(self):
        policy = controller(policy_class("online_critical_pi"))
        original = controller(OnlineCriticalPI)
        for hour, day, temp, mode in [(10.5, 6.5, 298., "holiday"), (4.5, 0, 292., "recovery"),
                                      (9.5, 0, 299., "work"), (20.5, 0, 295., "night")]:
            obs = observation(hour, day, temp)
            expected = original.get_action(obs)
            actual = policy.get_action(obs)
            self.assertEqual(policy.diagnostics["mode"], mode)
            for key, dtype in (("continuous_action", np.float32), ("discrete_action", np.int32)):
                self.assertEqual(actual[key].dtype, dtype)
                np.testing.assert_array_equal(actual[key], expected[key])

    def test_fit_and_checkpoint_preserve_adaptation(self):
        policy = controller(policy_class("online_critical_pi"))
        samples = deque(maxlen=policy.WINDOW)
        for i in range(policy.ADAPT_WARMUP):
            t, u = math.sin(i), .4 * math.cos(i)
            samples.append((295 + t, u, -.02 * t - .2 * u))
        policy._thermal_samples["VAV_1"] = samples
        policy._adaptive_steps = policy.ADAPT_WARMUP - 1
        policy.get_action(observation(8.5))
        self.assertEqual(policy.diagnostics["adapted_vavs"], 1)
        self.assertNotEqual(policy._zone_gains("VAV_1"), (policy.KP, policy.KI))
        resumed = pickle.loads(pickle.dumps(policy))
        for _ in range(policy.ADAPT_EVERY):
            obs = observation(9.5)
            actions = policy.get_action(obs)
            restored = resumed.get_action(obs)
            for key in actions:
                np.testing.assert_array_equal(actions[key], restored[key])
        self.assertEqual(policy._thermal_samples, resumed._thermal_samples)
        self.assertEqual(policy.diagnostics, resumed.diagnostics)
