"""Small deterministic tests for scheduling, actuator mapping and the planning heuristic."""

import math
import unittest
from unittest.mock import patch

import numpy as np
from policies import eco_pi


def controller(**changes):
    fields = ["hod_sin_000", "hod_cos_000", "dow_sin_000", "dow_cos_000",
              "ahs_ahu_1_outside_air_temperature_sensor", "VAV_1_zone_air_temperature_sensor",
              "VAV_2_zone_air_temperature_sensor"]
    m = dict(observation_field_names=fields, morning_start_hour=6, evening_start_hour=19,
             comfort_temp_window=(294., 297.), eco_temp_window=(289., 298.),
             ahu_zone_assignments={"ahu_1": ["room_1", "room_2"]},
             zone_action_indices={
                 f"VAV_{i}": {"supply_air_damper_percentage_command": i*2+3,
                              "reheat_valve_percentage_command": i*2+4} for i in (1, 2)},
             temp_indices=[0], pressure_indices=[1, 4], recirculation_indices=[2],
             water_indices=[3], n_discrete_action=2, n_continuous_action=9,
             observation_normalization_metadata={
                 "zone_air_temperature_sensor": dict(sample_mean=295., sample_std=5.),
                 "outside_air_temperature_sensor": dict(sample_mean=295., sample_std=10.)},
             action_normalization_metadata={
                 "ahu_1_supply_air_temperature_setpoint": dict(min_native_value=285.,
                                                             max_native_value=305.)})
    return eco_pi.Policy({**m, **changes}, None)


def observation(hour, day=0, outside=273., temps=(295., 295.)):
    h, d = hour * math.tau / 24, day * math.tau / 7
    return np.array([math.sin(h), math.cos(h), math.sin(d), math.cos(d),
                     outside, *[(t - 295.)/5 for t in temps]], dtype=np.float32)


class EcoTests(unittest.TestCase):
    def test_weather_and_deadline_adjust_plan(self):
        def plan(outside, hours):
            return eco_pi.plan_setback(np.array([295.]), outside, hours, (294., 297.),
                                       (289., 298.), False)
        self.assertGreater(plan(250, 11)[0][0], plan(278, 11)[0][0])
        self.assertLess(plan(313, 11)[1][0], plan(292, 11)[1][0])
        self.assertGreater(plan(258, 4)[0][0], plan(258, 11)[0][0])

    def test_friday_to_holiday_monday_and_next_workday(self):
        policy = controller(start_timestamp="2023-01-13", non_work_dates=["2023-01-16"])
        for day, hour, mode, hours in [(4, 19, "night", 83), (5, 10, "holiday", 68),
                                       (6, 10, "holiday", 44), (0, 10, "holiday", 20),
                                       (1, 6, "work", 0)]:
            a = policy.get_action(observation(hour, day))
            self.assertEqual(policy.diagnostics["mode"], mode)
            self.assertEqual(policy.diagnostics["hours_to_work"], hours)
            self.assertEqual(a["discrete_action"][0], int(mode == "work"))

    def test_weak_protection_and_recovery(self):
        policy = controller()
        idle = policy.get_action(observation(20, temps=(283., 295.)))
        self.assertAlmostEqual(idle["continuous_action"][6], 2 * eco_pi.IDLE_CAP - 1)
        warm = policy.get_action(observation(5.5, day=1, temps=(292., 295.)))
        self.assertEqual(policy.diagnostics["mode"], "recovery")
        self.assertEqual(policy.diagnostics["recovering_zones"], 1)
        self.assertGreater(warm["continuous_action"][6], idle["continuous_action"][6])
        self.assertLess(warm["continuous_action"][6], 1.)
        self.assertEqual(warm["continuous_action"][8], -1.)
        last = policy.get_action(observation(5 + 55/60, day=1, temps=(292., 295.)))
        self.assertEqual(last["continuous_action"][6], 1.)
        policy.get_action(observation(6, day=1))
        self.assertEqual(policy.diagnostics["mode"], "work")
        cool = controller().get_action(observation(5.5, outside=310., temps=(300., 295.)))
        self.assertEqual(cool["discrete_action"].tolist(), [1, 0])
        self.assertAlmostEqual(cool["continuous_action"][0], -.7)

    def test_guard_and_bounds(self):
        policy = controller()
        heating = policy.get_action(observation(8, temps=(290., 290.)))
        cooling = policy.get_action(observation(9, temps=(299., 299.), outside=290.))
        fresh = controller().get_action(observation(9, temps=(299., 299.), outside=290.))
        self.assertLess(cooling["continuous_action"][5], fresh["continuous_action"][5])
        self.assertEqual(fresh["continuous_action"][2], -1)
        for a in [heating, cooling, fresh]:
            self.assertEqual(a["continuous_action"].dtype, np.float32)
            self.assertEqual(a["discrete_action"].dtype, np.int32)
            self.assertTrue((np.abs(a["continuous_action"]) <= 1).all())

    def test_cache_and_outdoor_change(self):
        policy = controller()
        with patch.object(eco_pi, "plan_setback", wraps=eco_pi.plan_setback) as plan:
            for i in range(7):
                policy.get_action(observation(20 + i/12))
            self.assertEqual(plan.call_count, 2)
            policy.get_action(observation(21, outside=280.))
            self.assertEqual(plan.call_count, 3)

    def test_schedule_holiday_and_no_persistent_cooling(self):
        policy = controller(start_timestamp="2023-01-23", holidays={23})
        hot = policy.get_action(observation(10, outside=311., temps=(304., 295.)))
        self.assertEqual(policy.diagnostics["mode"], "holiday")
        self.assertEqual(hot["discrete_action"].tolist(), [1, 0])
        idle = policy.get_action(observation(10 + 5/60, outside=311.))
        self.assertEqual(idle["discrete_action"].tolist(), [0, 0])
