"""Run independent climates in parallel, with a barrier between periods."""

import argparse
import gc
import hashlib
import inspect
import json
import multiprocessing
import os
import re
import shutil
import signal
import sys
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path
from time import perf_counter

import yaml

from . import ROOT, snapshot_files

DEFAULT_CHECKPOINT_INTERVAL = 12
DEFAULT_WORKERS = 3
_stop = None


def scenario_order(folder):
    """Visit every climate in a period before advancing to the next period."""
    climate, separator, period = folder.name.rpartition("_")
    if separator and period.isdecimal():
        return (int(period), climate, folder.name)
    return (float("inf"), folder.name, folder.name)


def scenarios(source, steps=None):
    folders = sorted((p for p in source.iterdir() if p.is_dir() and not p.name.startswith(".")),
                     key=scenario_order)
    if not folders:
        raise ValueError(f"시나리오가 없습니다. {source}")
    targets = {}
    for folder in folders:
        cfg = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
        sim = cfg["simulation"]
        full = int(sim["num_days_in_episode"] * 86400 / sim["time_step_sec"])
        if full < 1 or (steps and steps > full):
            raise ValueError(f"{folder.name}에서 가능한 스텝 수는 1~{full}입니다.")
        targets[folder] = steps or full
    return targets


def signature(targets, cls):
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    code = {base.__module__: digest(Path(inspect.getfile(base)))
            for base in cls.__mro__ if base is not object}
    inputs = {}
    for folder, steps in targets.items():
        gin = folder / "config.gin"
        paths = [gin, folder / "config.yaml"]
        for key in ("weather_csv_path", "floor_plan_filepath", "zone_map_filepath"):
            match = re.search(rf"^{key}\s*=\s*(.+)$", gin.read_text(encoding="utf-8"), re.M)
            if not match:
                raise ValueError(f"{gin}에 {key} 경로가 없습니다.")
            paths.append(Path(json.loads(match[1])))
        inputs[folder.name] = dict(steps=steps, files={p.name: digest(p) for p in paths})
    return dict(version=1, policy=code, scenarios=inputs)


@contextmanager
def exclusive_run(root):
    # An OS lock disappears automatically even after a process is killed.
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError(f"동일한 실험이 이미 실행 중이거나 잠글 수 없습니다. {root}") from error
        yield


def check_plan(root, plan):
    path = root / "batch.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != plan:
            raise ValueError("정책 또는 시나리오가 바뀌었습니다. 원본으로 복원하거나 --run-id v2로 새 실험을 시작하세요.")
    else:
        if any(p.name not in {".lock", "batch.tmp"} for p in root.iterdir()):
            raise ValueError(f"기존 결과를 보호하기 위해 중단합니다. {root}의 batch.json을 확인하세요.")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(plan, indent=2), encoding="utf-8")
        snapshot_files.replace_with_retry(tmp, path)


def status(root, targets, name):
    complete = progress = 0
    for folder, steps in targets.items():
        dst = root / folder.name / name
        summary = dst / "summary.json"
        if summary.exists():
            count = json.loads(summary.read_text(encoding="utf-8"))["total_steps"]
            complete += 1
            label = "완료"
        elif count := snapshot_files.saved_steps(dst):
            label = "저장"
        else:
            label, count = "대기", 0
        print(f"{folder.name:18} {label}  {count:5}/{steps}")
        progress += count
    print(f"완료 {complete}/{len(targets)}개  저장된 스텝 {progress:,}/{sum(targets.values()):,}")


def run_scenario(folder, output, name, cls, steps, budget, interval):
    from . import checkpoint
    from .evaluate import official, prepare_environment, save_results, timed_action
    from .trajectory import TrajectoryTracker

    dst = output / name
    dst.mkdir(parents=True, exist_ok=True)
    snapshot, history = snapshot_files.latest(dst), dst / "history.bin"
    header = checkpoint.read_header(snapshot) if snapshot else {}
    start = header.get("step", 0)
    seconds = header.get("seconds", 0.)
    print(f"  {folder.name}  {start}/{steps} 스텝 완료", flush=True)
    for config in ("config.yaml", "config.gin"):
        shutil.copyfile(folder / config, output / config)
    env, metadata = prepare_environment(folder)
    if steps > env.steps_per_episode:
        raise ValueError(f"{folder.name}의 config.gin과 평가 기간이 맞지 않습니다.")
    with (TrajectoryTracker(env, dst, metadata, cls, offsets=header.get("offsets")) as tracker,
          history.open("r+b" if header else "w+b") as log,
          checkpoint.CheckpointWriter() as writer):
        if header:
            policy = checkpoint.restore(snapshot, header, log, tracker)
        else:
            policy = cls(metadata, env.action_spec())
            tracker.reset()
        done = header.get("done", False)
        end = steps if budget is None else min(steps, start + budget)
        while not done and len(tracker.rewards) < end:
            writer.check()
            raw = timed_action(policy, tracker, tracker.last_obs)
            action = official.validate_action(raw, env.action_spec())
            before = perf_counter()
            _, _, terminated, truncated, _ = tracker.step(action)
            seconds += perf_counter() - before
            count = len(tracker.rewards)
            done = bool(terminated or truncated or count == steps)
            checkpoint.append_history(log, tracker)
            if _stop is not None and _stop.is_set():
                end = count
            if done or count == end or count % interval == 0:
                message = None
                if count <= start + interval or count % 60 == 0 or count == end or done:
                    message = f"  {folder.name}  {count}/{steps} 저장  {tracker.time}"
                checkpoint.commit(dst, log, tracker, policy, seconds, done, writer, message)
        used = len(tracker.rewards) - start
        if not done:
            return used
        tracker.finish()

    # Publish the summary last. Interrupted exports can be rebuilt from the final checkpoint.
    staging = dst / ".export"
    save_results(tracker, folder, staging, name, steps, seconds / len(tracker.rewards))
    for file in ("timeseries.csv", "ahu_log.csv", "reward_components.csv", "summary.json"):
        snapshot_files.replace_with_retry(staging / name / file, dst / file)
    (staging / name).rmdir()
    staging.rmdir()
    snapshot_files.discard_old(dst)
    try:
        history.unlink()
    except PermissionError:
        print(f"완료된 실험의 임시 이력 파일이 사용 중입니다. {history}", flush=True)
    return used


def _init_worker(stop):
    global _stop
    _stop = stop
    # The parent handles Ctrl+C. Finish an in-flight step and drain its writer.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[key] = "1"


def _run_worker(*args):
    if _stop.is_set():
        return
    gc.collect()  # Release the previous floor plan before loading a new one.
    run_scenario(*args)


def _jobs(root, targets, name, cls, budget, interval):
    # Reserve the global step limit in scenario order, independent of worker speed.
    for folder, steps in sorted(targets.items(), key=lambda item: scenario_order(item[0])):
        output = root / folder.name
        dst = output / name
        if (dst / "summary.json").is_file():
            continue
        if budget is not None:
            if budget <= 0:
                break
            remaining = steps - snapshot_files.saved_steps(dst)
            if remaining < 0:
                raise ValueError(f"저장된 스텝 수가 평가 기간을 초과합니다. {dst}")
        yield (folder, output, name, cls, steps, budget, interval)
        if budget is not None:
            budget -= remaining


def run_batch(root, targets, name, cls, budget=None, interval=DEFAULT_CHECKPOINT_INTERVAL,
              workers=DEFAULT_WORKERS):
    with exclusive_run(root):
        check_plan(root, signature(targets, cls))
        jobs = list(_jobs(root, targets, name, cls, budget, interval))
        if workers == 1 or len(jobs) < 2:
            for job in jobs:
                gc.collect()
                run_scenario(*job)
            return
        context = multiprocessing.get_context("spawn")
        stop = context.Event()
        with ProcessPoolExecutor(max_workers=workers, mp_context=context,
                                 initializer=_init_worker, initargs=(stop,)) as pool:
            try:
                for period, group in groupby(jobs, key=lambda job: scenario_order(job[0])[0]):
                    print(f"기간 {period}  최대 {workers}개 기후 동시 실행", flush=True)
                    futures = {pool.submit(_run_worker, *job) for job in group}
                    while futures:
                        # A finite wait lets the Windows parent handle Ctrl+C promptly.
                        finished, futures = wait(futures, timeout=.5, return_when=FIRST_COMPLETED)
                        for future in finished:
                            future.result()
            except BaseException:
                stop.set()
                raise


def main():
    parser = argparse.ArgumentParser(description="건물 하나의 모든 기후 시나리오를 평가하고 자동으로 이어서 실행합니다.")
    parser.add_argument("--seed", type=int, default=100425)
    parser.add_argument("--policy", default="eco_pi")
    parser.add_argument("--run-id", help="같은 설정으로 별도 실험을 시작할 때 붙이는 이름")
    parser.add_argument("--steps", type=int, help="시나리오별 평가 길이 (기본은 전체 기간)")
    parser.add_argument("--max-steps", type=int, help="이번 호출에서 추가로 실행할 총 스텝 수")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, choices=(1, 2, 3),
                        help="동시에 평가할 기후 수 (기본 %(default)s)")
    parser.add_argument("--checkpoint-every", type=int, default=DEFAULT_CHECKPOINT_INTERVAL,
                        help="체크포인트 저장 간격 (기본 %(default)s스텝)")
    parser.add_argument("--status", action="store_true", help="진행 상황만 조회")
    args = parser.parse_args()
    if any(n is not None and n < 1 for n in (args.steps, args.max_steps, args.checkpoint_every)):
        parser.error("스텝 수와 저장 간격은 1 이상이어야 합니다.")
    if not args.policy.isidentifier() or (args.run_id is not None and not re.fullmatch(r"[\w-]+", args.run_id)):
        parser.error("정책 이름 또는 실험 이름이 올바르지 않습니다.")
    source = ROOT / "scenarios" / f"seed_{args.seed}"
    label = f"batch_{source.name}_{args.policy}"
    if args.steps:
        label += f"_{args.steps}steps"
    if args.run_id:
        label += f"_{args.run_id}"
    root = ROOT / "results" / label / source.name
    print(f"결과 폴더  {root}", flush=True)
    try:
        targets = scenarios(source, args.steps)
        if args.status:
            status(root, targets, args.policy)
            return
        from .evaluate import policy_class
        cls = policy_class(args.policy)
        print(f"{args.policy}  {len(targets)}개 시나리오  총 {sum(targets.values()):,}스텝"
              f"  체크포인트 간격 {args.checkpoint_every}스텝", flush=True)
        run_batch(root, targets, args.policy, cls, args.max_steps, args.checkpoint_every, args.workers)
        status(root, targets, args.policy)
    except KeyboardInterrupt:
        print("\n실험 중단. 같은 명령으로 마지막으로 저장한 스텝 다음부터 이어서 실행할 수 있습니다.")
        sys.exit(130)
    except PermissionError as error:
        parser.error(f"파일에 접근할 수 없습니다. {error}\n파일을 사용 중인 프로그램을 닫고 같은 명령을 다시 실행하세요. 마지막 저장 지점에서 재개합니다.")
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
