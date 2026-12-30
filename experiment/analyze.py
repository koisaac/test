"""Collect each completed policy run without mixing different scenarios or durations."""

import argparse
import csv
import json
from pathlib import Path

from . import ROOT


def _value(text):
    if text in ("True", "False", ""):
        return {"True": True, "False": False, "": None}[text]
    try:
        return int(text) if text.isdigit() else float(text)
    except ValueError:
        return text


def _select(folder, table, first, last):
    """Read only the selected keys from a chronologically ordered log."""
    with (folder / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        names = next(reader)
        for row in reader:
            key = int(row[0])
            if key > last:
                break
            if key >= first:
                yield dict(zip(names, map(_value, row), strict=True))


def load_step(folder, step):
    """Join one policy decision with the observations and physical state on both sides."""
    folder = Path(folder)
    if not (folder / "transitions.csv").is_file():
        raise ValueError(f"스텝 기록이 없습니다. 새 평가의 정책 결과 폴더를 지정하세요: {folder}")
    t = next(_select(folder, "transitions", step, step), None)
    if t is None:
        raise ValueError(f"기록되지 않은 스텝입니다: {step} (첫 스텝은 0)")
    schema = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    before, after = _select(folder, "observations", t["obs_id"], t["next_obs_id"])
    action, = _select(folder, "actions", step, step)
    native, = _select(folder, "native_actions", step, step)
    decision = (next(_select(folder, "decisions", step, step), None)
                if (folder / "decisions.csv").is_file() else None)
    return {
        "transition": t,
        "decision": decision,
        "observation": {name: before[name] for name in schema["observation"]},
        "action": {key: {name: action[name] for name in schema[key]}
                   for key in ("continuous_action", "discrete_action")},
        "native_action": {k: v for k, v in native.items() if k not in ("step", "timestamp")},
        "next_observation": {name: after[name] for name in schema["observation"]},
        **{table: list(_select(folder, table, step, step)) for table in ("zones", "vavs", "ahus")},
    }


def summarize(results, output):
    rows = []
    for file in sorted(results.glob("*/*/*/*/summary.json")):
        run, building, weather, policy, _ = file.relative_to(results).parts
        summary = json.loads(file.read_text(encoding="utf-8"))
        rows.append(dict(run=run, building=building, weather=weather, policy=policy, **{
            k: v for k, v in summary.items() if k not in {"building", "weather", "policy"}
        }))
    if not rows:
        raise ValueError(f"완료된 평가가 없습니다: {results}")
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description="완료된 정책 평가를 한 CSV로 모읍니다.")
    parser.add_argument("--policy-dir", type=Path, help="상세 조회할 정책 결과 폴더")
    parser.add_argument("--step", type=int, help="상세 조회할 스텝 번호 (0부터 시작)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (args.policy_dir is None) != (args.step is None):
        parser.error("--policy-dir과 --step을 함께 입력하세요.")
    try:
        if args.policy_dir is not None:
            folder = args.policy_dir.resolve()
            record = load_step(folder, args.step)
            run = folder.parents[2].name
            base = ROOT / "analysis" / run
            if run.startswith("batch_"):
                base = base / folder.parents[1].name / folder.parent.name
            output = args.output or base / folder.name / f"step_{args.step}.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"스텝 {args.step} 상세 기록  {output}")
            return
        output = args.output or ROOT / "analysis" / "comparison.csv"
        count = summarize(ROOT / "results", output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"평가 {count}건 정리 완료  {output}")
