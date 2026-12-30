"""Per-step evaluation logs. The official runner still owns policy calls and simulation."""

import csv
import inspect
import json
import shutil
from collections import defaultdict
from contextlib import ExitStack, contextmanager

import numpy as np

from smart_buildings.evaluate import SimulationTracker
from smart_buildings.smart_control.environment.environment import (
    all_actions_accepted, is_discrete_setpoint,
)
from smart_buildings.smart_control.utils.conversion_utils import proto_to_pandas_timestamp


def snapshot_policy(cls, folder):
    """Save the defining module and inherited controllers, e.g. example + PID."""
    source = folder / "policy_source"
    source.mkdir(exist_ok=True)
    modules = {}
    for base in cls.__mro__:
        if base is object or base.__module__ in modules:
            continue
        module = inspect.getmodule(base)
        path = inspect.getsourcefile(module) if module and hasattr(module, "__file__") else None
        if not path:
            continue
        filename = base.__module__ + ".py"
        shutil.copyfile(path, source / filename)
        modules[base.__module__] = filename
    return {"class": f"{cls.__module__}.{cls.__qualname__}", "modules": modules}


class StepMetrics:
    """Receive the simulator's existing messages without querying occupancy again."""

    info = None
    response = None
    action = None

    @contextmanager
    def collect(self, env):
        """Share the environment's results with the tracker for this step only."""
        sim = env.building.simulator
        building = sim.building
        original_means = building.get_zone_average_temps
        original_reward = env.get_reward_info_and_response
        previous = env.metrics_writer
        grid = timestamp = means = None

        def zone_means():
            nonlocal grid, timestamp, means
            # The solve replaces the grid. The clock advances after convection.
            if grid is not building.temp or timestamp != sim.current_timestamp:
                means = original_means()
                grid, timestamp = building.temp, sim.current_timestamp
            return means.copy()

        def reward_once():
            if self.response is None:
                return original_reward()
            return self.info, self.response

        try:
            env._metrics_writer = self
            env.get_reward_info_and_response = reward_once
            building.get_zone_average_temps = zone_means
            yield zone_means
        finally:
            building.get_zone_average_temps = original_means
            env.get_reward_info_and_response = original_reward
            env._metrics_writer = previous

    def write_action_response(self, action, timestamp):
        self.action = action

    def write_reward_info(self, info, timestamp):
        # SimulationTracker also asks for the reward after env.step. Keep the first.
        if self.info is None:
            self.info = info

    def write_reward_response(self, response, timestamp):
        if self.response is None:
            self.response = response

    def write_observation_response(self, response, timestamp):
        pass  # The exact policy input is the normalized vector returned by the env.

    def write_building_image(self, image, timestamp):
        pass


def zone_comfort(temp, low, high, occupants, minutes):
    cold = max(0.0, low - temp)
    hot = max(0.0, temp - high)
    violation = minutes if cold or hot else 0.0
    return dict(too_cold_k=cold, too_hot_k=hot, violation_minutes=violation,
                occupied_violation_minutes=violation if occupants > 0 else 0.0,
                violation_person_minutes=violation * occupants,
                violation_degree_minutes=(cold + hot) * minutes)


def equipment(tracker):
    ahus = {
        a.device_id(): dict(run=int(a.run_command), supply_setpoint_k=a.supply_air_temperature_setpoint,
                            pressure_setpoint_pa=a.supply_air_static_pressure_setpoint,
                            recirculation=a.recirculation, flow_m3_s=a.air_flow_rate)
        for a in tracker.ahus
    }
    vavs = {
        name: dict(damper=v.damper_setting, reheat_valve=v.reheat_valve_setting,
                   flow_m3_s=v.flow_rate_demand)
        for name, v in tracker.vavs.items()
    }
    return ahus, vavs


def before_after(before, after):
    return {**{key + "_before": value for key, value in before.items()},
            **{key + "_after": value for key, value in after.items()}}


class TrajectoryTracker(SimulationTracker):
    """Stream high-dimensional data to CSV and retain the original summary logs."""

    def __init__(self, env, folder, metadata, cls, *, offsets=None):
        super().__init__(env, capture_snapshots=False)
        self.folder = folder
        self.stack = ExitStack()
        self.files = {}
        self.tables = {}
        self.offsets = offsets or {}
        self.sim = env.building.simulator
        self.totals = defaultdict(float)
        self.policy_ms = []
        self.zone_totals = defaultdict(lambda: defaultdict(float))
        names = [str(name) for name in env.action_names]
        self.continuous = [n for n in names if not is_discrete_setpoint(n)]
        self.discrete = [n for n in names if is_discrete_setpoint(n)]
        if offsets is not None:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if (manifest["observation"] != list(env.field_names)
                    or manifest["continuous_action"] != self.continuous
                    or manifest["discrete_action"] != self.discrete):
                raise ValueError("체크포인트와 현재 환경의 관측 또는 행동 순서가 다릅니다.")
            for table, size in offsets.items():
                path = folder / (table + ".csv")
                if path.stat().st_size < size:
                    raise ValueError(f"기록이 체크포인트보다 짧습니다. {path}")
                with path.open("r+b") as stream:
                    stream.truncate(size)
            return
        manifest = {
            "policy": snapshot_policy(cls, folder),
            "start_timestamp": metadata.get("start_timestamp"),
            "time_step_sec": metadata.get("time_step_sec"),
            "non_work_dates": metadata.get("non_work_dates", []),
            "observation": list(env.field_names),
            "continuous_action": self.continuous,
            "discrete_action": self.discrete,
            "ahu_zone_assignments": metadata["ahu_zone_assignments"],
            "vav_zones": {k: self.sim._hvac.get_zones_for_vav(k) for k in self.vavs},
            "timeseries_vav_order": list(self.vavs),
            "ahu_log_order": [a.device_id() for a in self.ahus],
            "observation_normalization": metadata["observation_normalization_metadata"],
            "action_normalization": metadata["action_normalization_metadata"],
        }
        (folder / "manifest.json").write_text(
            json.dumps(manifest, indent=2, default=float), encoding="utf-8"
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stack.close()

    def write(self, table, **row):
        if table not in self.tables:
            mode = "a" if table in self.offsets else "w"
            file = self.stack.enter_context(
                (self.folder / (table + ".csv")).open(mode, encoding="utf-8", newline="")
            )
            self.files[table] = file
            self.tables[table] = csv.DictWriter(file, fieldnames=list(row))
            if mode == "w":
                self.tables[table].writeheader()
        self.tables[table].writerow(row)

    def observation(self, index, obs):
        fields = dict(zip(self.env.field_names, np.asarray(obs).tolist(), strict=True))
        self.write("observations", obs_id=index, timestamp=self.time, **fields)

    def record_decision(self, elapsed_ms, diagnostics):
        self.policy_ms.append(elapsed_ms)
        if isinstance(diagnostics, dict):
            self.write("decisions", step=len(self.rewards), timestamp=self.time,
                       policy_ms=elapsed_ms, **diagnostics)

    def reset(self):
        super().reset()
        self.time = self.env.building.current_timestamp.isoformat()
        self.temps = self.sim.building.get_zone_average_temps()
        self.ahus_before, self.vavs_before = equipment(self)
        self.observation(0, self.last_obs)

    def step(self, action):
        step = len(self.rewards)
        capture = StepMetrics()
        with capture.collect(self.env) as zone_means:
            result = super().step(action)
            after = zone_means()
        obs, reward, terminated, truncated, _ = result
        start = self.time
        self.time = self.env.building.current_timestamp.isoformat()
        self.observation(step + 1, obs)
        self.write("actions", step=step, timestamp=start,
                   **dict(zip(self.continuous, action["continuous_action"].tolist(), strict=True)),
                   **dict(zip(self.discrete, action["discrete_action"].tolist(), strict=True)))
        requests = capture.action.request.single_action_requests
        self.write("native_actions", step=step, timestamp=start,
                   **{name: request.continuous_value for name, request in
                      zip(self.env.action_names, requests, strict=True)})
        self.ahu_log[-1]["step"] = step
        components = self.reward_components[-1]
        components["step"] = step
        info = capture.info
        fn = self.env.reward_function
        seconds = fn._get_delta_time_sec(info)
        power = float(fn._sum_electricity_energy_rate(info))
        gas = float(fn._sum_natural_gas_energy_rate(info))
        energy = dict(electricity_kwh=power * seconds / 3600000,
                      natural_gas_kwh=gas * seconds / 3600000)
        energy["total_energy_kwh"] = sum(energy.values())
        zones, temp_change = self.record_zones(step, info, seconds / 60, after)
        self.record_equipment(step)
        for key, value in {**energy, **zones}.items():
            self.totals[key] += value
        self.write(
            "transitions", step=step, obs_id=step, next_obs_id=step + 1,
            timestamp_before=start, timestamp_after=self.time,
            reward_start_utc=proto_to_pandas_timestamp(info.start_timestamp).isoformat(),
            reward_end_utc=proto_to_pandas_timestamp(info.end_timestamp).isoformat(),
            duration_s=seconds, reward=reward, terminated=terminated, truncated=truncated,
            policy_ms=self.policy_ms[-1] if self.policy_ms else None,
            action_accepted=all_actions_accepted(capture.action),
            occupancy=capture.response.total_occupancy,
            outside_air_k=self.ahu_log[-1]["outside_air"],
            electricity_w=power, natural_gas_w=gas, **energy, **zones,
            **temp_change,
            **{k: v for k, v in components.items()
               if k not in ("step", "timestamp", "total_occupancy")},
        )
        for file in self.files.values():
            file.flush()
        return result

    def record_zones(self, step, info, minutes, after):
        totals = defaultdict(float)
        for zone, temp in after.items():
            z = info.zone_reward_infos[zone]
            low, high = z.heating_setpoint_temperature, z.cooling_setpoint_temperature
            comfort = zone_comfort(z.zone_air_temperature, low, high, z.average_occupancy, minutes)
            self.write("zones", step=step, zone=zone, temp_before_k=self.temps[zone],
                       temp_after_k=temp, delta_temp_k=temp - self.temps[zone],
                       reward_temp_k=z.zone_air_temperature, occupancy=z.average_occupancy,
                       heating_setpoint_k=low, cooling_setpoint_k=high,
                       airflow_m3_s=z.air_flow_rate, **comfort)
            for key in ("violation_minutes", "occupied_violation_minutes",
                        "violation_person_minutes", "violation_degree_minutes"):
                self.zone_totals[zone][key] += comfort[key]
                totals[key] += comfort[key]
        before_mean = float(np.mean(list(self.temps.values())))
        after_mean = float(np.mean(list(after.values())))
        change = dict(mean_temp_before_k=before_mean, mean_temp_after_k=after_mean,
                      delta_mean_temp_k=after_mean - before_mean)
        self.temps = after
        return dict(violation_zone_minutes=totals["violation_minutes"],
                    occupied_violation_zone_minutes=totals["occupied_violation_minutes"],
                    violation_person_minutes=totals["violation_person_minutes"],
                    violation_zone_degree_minutes=totals["violation_degree_minutes"]), change

    def record_equipment(self, step):
        ahus, vavs = equipment(self)
        for key, state in ahus.items():
            self.write("ahus", step=step, ahu=key, **before_after(self.ahus_before[key], state))
        for key, state in vavs.items():
            vav = self.vavs[key]
            self.write("vavs", step=step, vav=key, ahu=vav.air_handler.device_id(),
                       zones="|".join(self.sim._hvac.get_zones_for_vav(key)),
                       damper_command=vav.damper_command, reheat_valve_command=vav.reheat_valve_command,
                       **before_after(self.vavs_before[key], state))
        self.ahus_before, self.vavs_before = ahus, vavs

    def finish(self):
        for zone, totals in self.zone_totals.items():
            self.write("zone_summary", zone=zone, **totals)
