"""Fast setback and recovery controller. Only static metadata and current/past observations."""

import math
from datetime import date, timedelta

import numpy as np


# Lightweight estimates in K and hours. Costs are relative thermal loads, not kWh.
TAU_H = 40.0
RELAX_K = np.array([6., 4., 3., 2., 1., .5, 0.])[:, None]
IDLE_CAP = .35
PLAN_MINUTES = 30
KP, KI = .10, .005


def recovery_rates(outside, low, high):
    """Net K/h at strong effort; extreme outdoor temperatures slow recovery."""
    heat = max(.45, 1.8 - max(0., low - outside) / TAU_H)
    cool = max(.45, 1.5 - max(0., outside - high) / TAU_H)
    return heat, cool


def plan_setback(temps, outside, hours, comfort, eco, holiday):
    """Compare seven bands in one array operation, with no simulator rollouts."""
    low, high = comfort
    heat, cool = recovery_rates(outside, low, high)
    horizon = min(hours, 36.)
    x = horizon / TAU_H
    drift = -math.expm1(-x)
    # Constant exterior and a modest standby heat gain over a rolling horizon.
    free = temps + (outside + 3. - temps) * drift
    width = np.minimum(RELAX_K, 6. if holiday else 4.)
    lower = np.maximum(low - width, eco[0] - 3.)
    upper = np.minimum(high + width, eco[1] + 2.)
    held = np.clip(free, lower, upper)
    # Constant input needed to offset the free drift in a one-node RC model.
    maintenance = np.abs(held - free) * x / max(drift, 1e-9)
    correction = np.clip(held, low, high) - held
    gap = np.abs(correction)
    capacity = np.where(correction > 0, heat, cool) * min(3., hours)
    # Penalize a concentrated morning load and especially an unreachable target.
    recovery = gap + .12 * gap**2 / np.maximum(capacity, .01)
    score = maintenance + recovery + 8. * np.maximum(gap - capacity, 0.)**2
    pick = score.argmin(axis=0)
    return lower[pick, 0], upper[pick, 0]


class Policy:
    """Zone PI by day, limited protection and demand-driven prestart otherwise."""

    def __init__(self, building_meta_data, action_spec):
        m = building_meta_data
        fields = {name: i for i, name in enumerate(m["observation_field_names"])}
        self.clock = [fields[k] for k in ("hod_sin_000", "hod_cos_000", "dow_sin_000", "dow_cos_000")]
        self.oat = next(i for k, i in fields.items() if k.endswith("outside_air_temperature_sensor"))
        scales = m["observation_normalization_metadata"]
        self.temp_scale = scales["zone_air_temperature_sensor"]
        self.oat_scale = scales["outside_air_temperature_sensor"]
        self.comfort = tuple(m["comfort_temp_window"])
        self.eco = tuple(m["eco_temp_window"])
        self.open = m["morning_start_hour"]
        self.close = m["evening_start_hour"]
        self.dt = m.get("time_step_sec", 300) / 3600.
        self.start = date.fromisoformat(str(m["start_timestamp"])[:10]) if m.get("start_timestamp") else None
        self.holidays = set(m.get("holidays") or ())
        self.days_off = set(m.get("non_work_dates", ()))
        self.day = None
        self.last_weekday = None
        self.now_flag = fields.get("comfort_mode_now")
        self.soon_flag = fields.get("comfort_mode_soon")

        # Group by physical AHU number, not the alphabetical order of VAV sensors.
        groups = m["ahu_zone_assignments"]
        ahus = sorted(groups, key=lambda k: int(k.rsplit("_", 1)[-1]))
        ids = [room.replace("room_", "VAV_") for a in ahus for room in groups[a]]
        n = len(ids)
        counts = np.array([len(groups[a]) for a in ahus])
        self.counts = counts
        self.starts = counts.cumsum() - counts
        # Padded rows let one sort handle ragged AHU groups, including even medians.
        self.order = self.starts[:, None] + np.arange(counts.max())
        self.order[self.order >= (self.starts + counts)[:, None]] = n
        self.rows = np.arange(len(ahus))
        self.sensor = np.array([fields[v + "_zone_air_temperature_sensor"] for v in ids])
        channels = m["zone_action_indices"]
        self.damp = np.array([channels[v]["supply_air_damper_percentage_command"] for v in ids])
        self.valve = np.array([channels[v]["reheat_valve_percentage_command"] for v in ids])
        self.supply = np.array(m["temp_indices"])
        self.recirc = np.array(m["recirculation_indices"])
        self.water = m["water_indices"][0]
        self.pump = m["pressure_indices"][-1]
        self.n_actions = m["n_continuous_action"]
        if len(ahus) + 1 != m["n_discrete_action"] or np.any(counts == 0):
            raise ValueError("Expected one switch per populated AHU and one hot water switch.")
        # In these scenarios all zone actuators and recirculation use [0, 1].
        bounds = m["action_normalization_metadata"]

        def normalize(key, value):
            b = bounds[key]
            return 2 * (value - b["min_native_value"]) / (b["max_native_value"] - b["min_native_value"]) - 1
        self.cold_supply = np.array([normalize(a + "_supply_air_temperature_setpoint", 288.) for a in ahus])
        self.warm_supply = np.array([normalize(a + "_supply_air_temperature_setpoint", 305.) for a in ahus])
        self.integral = np.zeros(n)
        self.bias = np.zeros(n)
        self.guard = np.zeros(n, dtype=int)
        self.ambient_mean = None
        self.plan_interval = max(1, round(PLAN_MINUTES / (60 * self.dt)))
        self.plan_age = self.plan_interval
        self.recover = np.zeros(n, dtype=bool)
        self.diagnostics = {}
        self.idle = np.full(self.n_actions, -1., np.float32)
        self.idle[self.damp] = -.8
        self.idle[self.supply] = self.warm_supply
        self.idle[self.recirc] = 1.

    def _schedule(self, obs):
        hs, hc, ds, dc = (float(obs[i]) for i in self.clock)
        hour = (round(math.atan2(hs, hc) * 1440 / math.tau) % 1440) / 60.
        weekday = round(math.atan2(ds, dc) * 7 / math.tau) % 7
        if weekday != self.last_weekday:
            if self.last_weekday is None:
                self.day = self.start
            elif self.day is not None:
                self.day += timedelta(days=(weekday - self.last_weekday) % 7)
            self.last_weekday = weekday
            self.plan_age = self.plan_interval
            self.workdays = []
            for offset in range(15):
                day = self.day + timedelta(days=offset) if self.day else None
                holiday = day and (day.timetuple().tm_yday in self.holidays or day.isoformat() in self.days_off)
                if (weekday + offset) % 7 < 5 and not holiday:
                    self.workdays.append(offset)
        workday = 0 in self.workdays
        if workday and self.open <= hour < self.close:
            if self.now_flag is None or obs[self.now_flag] > .5:
                return "work", 0.
            workday = False
        if workday and 0 < self.open - hour <= 1 and self.soon_flag is not None and obs[self.soon_flag] < .5:
            workday = False
        offset = next((d for d in self.workdays if d or (workday and hour < self.open)), 15)
        return ("night" if workday else "holiday"), offset * 24 + self.open - hour

    def _demand(self, temps, outside, period, hours):
        low, high = self.comfort
        if period == "work":
            self.plan_age = self.plan_interval
            self.recover.fill(False)
            shift = min(.6, .4 * (high - low)) * np.clip(self.bias / .2, -1., 1.)
            target = np.clip((low + high) / 2 + shift, low + .3, high - .3)
            err = temps - target
            raw = KP * err + self.integral
            delta = KI * err * (self.dt * 12)
            self.integral += np.where((np.abs(raw) < 1.) | (raw * err < 0.), delta, 0.)
            np.clip(self.integral, -1., 1., out=self.integral)
            u = np.clip(KP * err + self.integral, -1., 1.)
            self.bias += (u - self.bias) * (self.dt / 12.)
            return u, low, high

        self.integral.fill(0.)
        if self.plan_age >= self.plan_interval or abs(outside - self.plan_oat) >= 2.:
            self.lower, self.upper = plan_setback(
                temps, outside, hours, self.comfort, self.eco, period == "holiday"
            )
            self.plan_age = 0
            self.plan_oat = outside
        self.plan_age += 1
        u = np.clip((temps - np.clip(temps, self.lower, self.upper)) / 2., -IDLE_CAP, IDLE_CAP)
        # Recheck the deadline every step, independently for each zone.
        heat, cool = recovery_rates(outside, low, high)
        error = temps - np.clip(temps, low + .3, high - .3)
        need_h = np.abs(error) / np.where(error < 0, heat, cool)
        self.recover |= (hours <= need_h + 2 * self.dt) & ((temps < low) | (temps > high))
        self.recover &= need_h > 0
        if self.recover.any():
            # A delayed sensor can otherwise request two full-power steps
            # even when the first step has already crossed the comfort edge.
            ceiling = np.minimum(1., .20 + .28 * np.abs(error))
            if hours < 1.5 * self.dt:
                # One interval left: prioritize zones still >0.5 K outside the band.
                ceiling = np.where((temps < low - .5) | (temps > high + .5), 1., ceiling)
            effort = np.minimum(ceiling, need_h / max(hours - self.dt, self.dt))
            u = np.where(self.recover, np.sign(error) * effort, u)
        return u, self.lower, self.upper

    def _actuate(self, temps, outside, u, work):
        if not work and not u.any():
            np.maximum(self.guard - 1, 0, out=self.guard)
            return {"continuous_action": self.idle.copy(),
                    "discrete_action": np.zeros(len(self.counts) + 1, dtype=np.int32)}
        a = np.full(self.n_actions, -1., np.float32)  # lowest static pressure
        active = work | self.recover
        boost = active & (u > 0) & (temps > self.comfort[1]) & (self.guard == 0)
        damper = .10 + .90 * np.abs(u) + .25 * boost
        valve = np.maximum(-u, 0.)
        self.guard = np.where(valve > .01, round(1 / self.dt), np.maximum(0, self.guard - 1))
        a[self.damp] = 2 * damper - 1
        a[self.valve] = 2 * valve - 1

        # Group reductions avoid a Python loop over AHUs at each simulation step.
        maximum = np.maximum.reduceat(u, self.starts)
        minimum = np.minimum.reduceat(u, self.starts)
        if work:
            ordered = np.sort(np.append(u, np.inf)[self.order], axis=1)
            cool = (ordered[self.rows, self.counts // 2]
                    + ordered[self.rows, (self.counts - 1) // 2]) > 0
        else:
            cool = maximum > 0
        run = work | (maximum > 0) | (minimum < 0)
        mean = np.add.reduceat(temps, self.starts) / self.counts
        economize = cool & (outside > 286.) & (outside < mean - 1.)
        a[self.recirc] = np.where(economize, -1., 1.)
        a[self.supply] = np.where(cool, self.cold_supply, self.warm_supply)
        heat = max(0., -float(minimum.min()))
        water_on = heat > 0
        a[self.water] = 2 * heat - 1  # 310–350 K
        a[self.pump] = 2 * max(.25, heat) - 1 if water_on else -1.
        np.clip(a, -1., 1., out=a)
        switches = np.empty(len(run) + 1, dtype=np.int32)
        switches[:-1] = run
        switches[-1] = water_on
        return {"continuous_action": a, "discrete_action": switches}

    def get_action(self, obs):
        period, hours = self._schedule(obs)
        temps = obs[self.sensor] * self.temp_scale["sample_std"] + self.temp_scale["sample_mean"]
        outside = float(obs[self.oat])
        # AHU-prefixed sensors in the supplied simulator are already in kelvin.
        if outside < 150.:
            outside = outside * self.oat_scale["sample_std"] + self.oat_scale["sample_mean"]
        if self.ambient_mean is None:
            self.ambient_mean = outside
        self.ambient_mean += (outside - self.ambient_mean) * (self.dt / 24.)
        estimate = .8 * outside + .2 * self.ambient_mean
        u, lower, upper = self._demand(temps, estimate, period, hours)
        work = period == "work"
        count = int(self.recover.sum())
        if count:
            lower = np.where(self.recover, self.comfort[0], lower)
            upper = np.where(self.recover, self.comfort[1], upper)
        self.diagnostics = dict(mode="recovery" if count else period, hours_to_work=hours,
                                outside_k=outside, planning_outside_k=estimate,
                                mean_lower_k=float(lower.mean()) if not work else lower,
                                mean_upper_k=float(upper.mean()) if not work else upper,
                                recovering_zones=count, max_demand=float(np.abs(u).max()))
        return self._actuate(temps, outside, u, work)
