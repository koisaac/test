"""Evaluate local or official policies using the competition runner's metrics."""

import argparse
import csv
import json
import shutil
from datetime import datetime, timedelta
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns

from . import ROOT
from .snapshot_files import replace_with_retry
from .trajectory import TrajectoryTracker
from .zone_temperatures import accelerate_zone_means
from smart_buildings import evaluate as official
from smart_buildings.smart_control.utils.conversion_utils import is_work_day


def policy_class(name):
    if not name.isidentifier():
        raise ValueError(f"정책 파일 이름을 확장자 없이 입력하세요: {name}")
    path = ROOT / "policies" / f"{name}.py"
    if path.is_file() and name != "__init__":
        return import_module(f"policies.{name}").Policy
    if name in official.POLICY_MAP:
        return official.POLICY_MAP[name]
    raise ValueError(f"정책을 찾지 못했습니다: {path} (기본 정책: {', '.join(official.POLICY_MAP)})")


def prepare_environment(folder):
    env = official.load_hybrid_environment(folder / "config.gin")
    accelerate_zone_means(env.building.simulator.building)
    env.metrics_path = None
    env._occupancy_normalization_constant = 125.0
    metadata = official.create_building_meta_data(env, folder)
    start = env.current_simulation_timestamp
    # Match the occupancy calendar, including holidays absent from the thermostat.
    days = int(env.steps_per_episode * env.time_step_sec / 86400) + 16
    dates = (start + timedelta(days=i) for i in range(days))
    metadata.update(start_timestamp=start.isoformat(), time_step_sec=env.time_step_sec,
                    non_work_dates=[d.date().isoformat() for d in dates if not is_work_day(d)])
    return env, metadata


def timed_action(policy, tracker, obs):
    begin = perf_counter_ns()
    action = official.get_policy_action(policy, obs)
    elapsed_ms = (perf_counter_ns() - begin) / 1e6
    tracker.record_decision(elapsed_ms, getattr(policy, "diagnostics", None))
    return action


def run_one(folder, output, name, cls, steps):
    env, metadata = prepare_environment(folder)
    destination = output / name
    destination.mkdir()
    with TrajectoryTracker(env, destination, metadata, cls) as tracker:
        policy = cls(metadata, env.action_spec())

        metrics = official.run_policy(env, tracker, lambda obs: timed_action(policy, tracker, obs), steps)
        tracker.finish()
    save_results(tracker, folder, output, name, steps, metrics["seconds_per_step"])


def save_results(tracker, folder, output, name, steps, seconds_per_step):
    destination = output / name
    summary = official.save_data(tracker, output, name)
    # Add the join key without parsing and rounding any of the original measurements.
    series = destination / "timeseries.csv"
    staged = destination / "timeseries.tmp"
    with series.open(encoding="utf-8", newline="") as src, staged.open(
        "w", encoding="utf-8", newline=""
    ) as dst:
        rows, writer = csv.reader(src), csv.writer(dst)
        writer.writerow([*next(rows), "step"])
        for step, row in enumerate(rows):
            writer.writerow([*row, step])
    replace_with_retry(staged, series)
    summary.update(tracker.totals)
    summary["avg_policy_ms"] = sum(tracker.policy_ms) / len(tracker.policy_ms)
    summary.update(seconds_per_step=seconds_per_step, scenario=str(folder),
                   building=folder.parent.name, weather=folder.name, requested_steps=steps)
    (output / name / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{name}  steps={summary['total_steps']}  avg_reward={summary['avg_reward']:.6f}")


def main():
    parser = argparse.ArgumentParser(description="시나리오 하나에서 정책을 평가합니다.")
    parser.add_argument("--scenario", type=Path, required=True, help="config.gin이 있는 폴더")
    parser.add_argument("--policies", nargs="+", default=["example"], help="정책 파일 이름 또는 공식 정책명")
    parser.add_argument("--steps", type=int, default=1, help="최대 평가 스텝 수 (기본 1)")
    args = parser.parse_args()
    folder = args.scenario.resolve()
    if args.steps < 1:
        parser.error("--steps는 1 이상이어야 합니다.")
    for filename in ("config.gin", "config.yaml", "floor_plan.npy", "zone_map.npy"):
        if not (folder / filename).is_file():
            parser.error(f"시나리오 파일이 없습니다: {folder / filename}")
    try:
        policies = {name: policy_class(name) for name in args.policies}
    except (ValueError, AttributeError) as error:
        parser.error(str(error))
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output = ROOT / "results" / run_id / folder.parent.name / folder.name
    output.mkdir(parents=True)
    shutil.copyfile(folder / "config.yaml", output / "config.yaml")
    shutil.copyfile(folder / "config.gin", output / "config.gin")
    print(f"평가 결과  {output}", flush=True)
    for name, cls in policies.items():
        run_one(folder, output, name, cls, args.steps)
