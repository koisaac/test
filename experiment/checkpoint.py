"""Step-boundary snapshots of the local flexible-floor-plan simulator.

Only load checkpoints created by this experiment in a trusted results directory.
The static geometry, weather data and sparse solver caches are rebuilt from gin.
"""

import gzip
import io
import json
import pickle
import random
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import _helperlib

from smart_buildings.smart_control.simulator.weather_controller import ReplayWeatherController

from .snapshot_files import publish

HISTORY = ("rewards", "occupancy", "timestamps", "zone_temps", "ahu_log",
           "reward_components", "policy_ms")
ENV_STATE = ("_step_count", "_global_step_count", "_episode_count", "_episode_ended",
             "_episode_cumulative_reward", "_last_observation_response", "_accumulator")
TRACKER_STATE = ("last_obs", "time", "temps", "ahus_before", "vavs_before", "totals", "_step_count")


class SnapshotWriter(pickle.Pickler):
    def persistent_id(self, obj):
        # All AHUs in these scenarios share the same replay weather configuration.
        if isinstance(obj, ReplayWeatherController):
            return "weather"
        return None


class SnapshotReader(pickle.Unpickler):
    def persistent_load(self, key):
        if key != "weather":
            raise pickle.UnpicklingError(key)
        return self.weather


def read_header(path):
    with path.open("rb") as stream:
        return json.loads(stream.readline())


def append_history(stream, tracker):
    # Append just one step instead of rewriting growing lists at every checkpoint.
    pickle.dump(tuple(getattr(tracker, key)[-1] for key in HISTORY), stream, protocol=5)


def _write_snapshot(folder, header, payload, message):
    staged = folder / "checkpoint.tmp"
    with staged.open("wb") as stream:
        stream.write((json.dumps(header) + "\n").encode())
        with gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=1) as compressed:
            compressed.write(payload)
    publish(staged, header["step"])
    if message:
        print(message, flush=True)


class CheckpointWriter:
    """At most one outstanding compression/write, drained on exit or interruption."""

    def __enter__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="snapshot")
        self.pending = None
        return self

    def check(self, *, wait=False):
        if self.pending is not None and (wait or self.pending.done()):
            self.pending.result()
            self.pending = None

    def submit(self, folder, header, payload, message):
        self.check(wait=True)
        self.pending = self.pool.submit(_write_snapshot, folder, header, payload, message)

    def __exit__(self, *exc):
        self.pool.shutdown(wait=True)
        self.check(wait=True)


def commit(folder, history, tracker, policy, seconds, done, writer, message=None):
    sim = tracker.sim
    sb = tracker.env.building
    history.flush()
    offsets = dict(tracker.offsets)
    for key, file in tracker.files.items():
        file.flush()
        offsets[key] = file.buffer.tell()
    header = dict(step=len(tracker.rewards), offsets=offsets, history=history.tell(),
                  seconds=seconds, done=done)
    state = dict(
        env={k: getattr(tracker.env, k) for k in ENV_STATE},
        tracker={k: getattr(tracker, k) for k in TRACKER_STATE},
        zones=dict(tracker.zone_totals), policy=policy,
        timestamp=sim._current_timestamp, temp=sim.building.temp, input_q=sim.building.input_q,
        mass=sim._solver._mass_temp, hvac=sim._hvac, devices=sb._device_map,
        occupancy=sb._occupancy, sim_occupancy=sim._occupancy,
        python_rng=random.getstate(), numpy_rng=np.random.get_state(),
        # StochasticConvectionSimulator uses Numba's independent numpy RNG.
        convection_rng=_helperlib.rnd_get_state(_helperlib.rnd_get_np_state_ptr()),
    )
    # Freeze mutable arrays, devices, policy and thread-local RNG on the simulator
    # thread. Only immutable bytes and the detached header go to the worker.
    payload = io.BytesIO()
    SnapshotWriter(payload, protocol=5).dump(state)
    writer.submit(folder, header, payload.getvalue(), message)


def restore(path, header, history, tracker):
    env = tracker.env
    sim = tracker.sim
    env.reset()
    with path.open("rb") as stream:
        stream.readline()
        with gzip.GzipFile(fileobj=stream, mode="rb") as compressed:
            reader = SnapshotReader(compressed)
            reader.weather = sim._weather_controller
            state = reader.load()
    # The HVAC graph and device lookup are serialized together to preserve aliases.
    sim._hvac = state["hvac"]
    env.building._device_map = state["devices"]
    tracker.ahus = sim._hvac.air_handler._ahus
    tracker.vavs = sim._hvac._vavs
    tracker.setpoint_schedule = sim._hvac.schedule
    env.building._occupancy = state["occupancy"]
    sim._occupancy = state["sim_occupancy"]
    sim._current_timestamp = state["timestamp"]
    sim.building.temp = state["temp"]
    sim.building.input_q = state["input_q"]
    sim._solver._mass_temp = state["mass"]
    vars(env).update(state["env"])
    vars(tracker).update(state["tracker"])
    tracker.zone_totals.update(state["zones"])
    history.seek(0)
    for _ in range(header["step"]):
        for key, value in zip(HISTORY, pickle.load(history), strict=True):
            getattr(tracker, key).append(value)
    if history.tell() != header["history"] or tracker._step_count != header["step"]:
        raise ValueError("체크포인트와 스텝 기록이 일치하지 않습니다.")
    history.truncate()
    random.setstate(state["python_rng"])
    np.random.set_state(state["numpy_rng"])
    _helperlib.rnd_set_state(_helperlib.rnd_get_np_state_ptr(), state["convection_rng"])
    return state["policy"]
