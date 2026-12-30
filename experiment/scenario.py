"""Create verified NeurIPS scenarios from a raw building seed and recorded weather."""

import argparse
import csv
import hashlib
import json
import math
import random
import sys
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import yaml

from . import ROOT
from .raw_building import FLOOR_KEYS, load_building, query_raw
from smart_buildings.smart_control.utils import scenario_generator as sg

OUTPUT = ROOT / "scenarios"
THERMAL_CSV = (ROOT.parent / "Smart_Buildings_Round2_Complete_Research" / "experiments"
               / "Round2_Default_Study" / "data" / "thermal" / "thermal_selection.csv")
STUDY_FIELDS = (
    "exterior_cv_conductivity", "exterior_cv_density", "exterior_cv_heat_capacity",
    "interior_wall_cv_conductivity", "interior_wall_cv_density", "interior_mass_cv_density",
)


def load_study_materials(thermal_csv=None):
    """Index the study's raw buildings, excluding the separate shipped cohort."""
    path = THERMAL_CSV if thermal_csv is None else Path(thermal_csv)
    if thermal_csv is None and not path.exists():
        print(f"경고: {path} 파일이 없어 연구 물성을 적용하지 않습니다. "
              "--thermal-csv로 위치를 지정하세요.", file=sys.stderr)
        return {}
    study = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = {"seed", "kind", *STUDY_FIELDS}.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path.name}에 필요한 열이 없습니다: {', '.join(sorted(missing))}")
        for row in reader:
            if row["kind"] != "default":
                continue
            seed = int(row["seed"])
            if seed in study:
                raise ValueError(f"{path.name}에 seed {seed}가 중복됐습니다.")
            values = {}
            for key in STUDY_FIELDS:
                try:
                    value = float(row[key])
                except (TypeError, ValueError):
                    raise ValueError(f"{path.name}의 seed {seed}, {key} 값이 잘못됐습니다.") from None
                if not math.isfinite(value) or value <= 0:
                    raise ValueError(f"{path.name}의 seed {seed}, {key} 값은 양의 유한수여야 합니다.")
                values[key] = value
            study[seed] = values
    return study


def resolve_materials(construction, overrides):
    if not isinstance(construction, str) or construction not in sg.CONSTRUCTIONS:
        raise ValueError(f"construction 선택 가능 값: {', '.join(sg.CONSTRUCTIONS)}")
    if not isinstance(overrides, dict):
        raise ValueError("materials는 물성 이름과 숫자로 구성된 매핑이어야 합니다.")
    preset = sg.CONSTRUCTIONS[construction]
    fields = asdict(preset)
    for key, value in overrides.items():
        if key not in fields:
            raise ValueError(f"알 수 없는 물성 {key}. 사용 가능 항목: {', '.join(fields)}")
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key}에는 0보다 큰 유한한 숫자를 입력하세요.")
    return replace(preset, **{k: float(v) for k, v in overrides.items()})


def reconstruct(row, floor_config):
    """Replay the shape RNG before splitting rooms, then verify every source hash."""
    seed = row["seed"]
    if not row["zone_check_pass"]:
        raise ValueError(
            f"seed {seed}의 최소 구역 면적은 {row['zone_area_min_m2']:.2f} m²로 "
            f"시뮬레이터 기준 {sg.MIN_ZONE_FLOOR_AREA_M2:g} m² 미만입니다. "
            "다른 seed를 선택하세요 (예: 100000, 101000)."
        )
    if row["predict_solver_fail"]:
        print(f"경고: seed {seed}는 raw에서 수치 해석 실패가 예측된 건물입니다.", file=sys.stderr)

    with sg._floor_plan_generation_lock:
        state, np_state = random.getstate(), np.random.get_state()
        try:
            random.seed(seed)
            np.random.seed(seed)
            plan = sg._create_floor_plan_generator(floor_config)
            plan.generate()
        finally:
            random.setstate(state)
            np.random.set_state(np_state)

    with np.load(row["mask"], allow_pickle=False) as data:
        shape = tuple(data["shape"])
        footprint = np.unpackbits(data["final"], count=math.prod(shape)).reshape(shape)
    if not np.array_equal(plan.floors[0].mask, footprint):
        raise ValueError(f"seed {seed}의 외곽 마스크가 raw와 다릅니다.")
    floor, zones = plan.export_for_simulator(), plan.export_zone_map()
    for key, array in (("footprint", footprint), ("floor_plan", floor), ("zone_map", zones)):
        if hashlib.sha256(array.tobytes()).hexdigest()[:16] != row[key + "_sha"]:
            raise ValueError(f"seed {seed}의 {key} 해시가 raw와 다릅니다.")

    # Zone IDs start at 1. AHU indices in zones_*.parquet start at 0.
    labels, names = plan.get_room_labels()
    areas = np.bincount(labels.ravel())[1:] * (sg.CONTROL_VOLUME_CM / 100) ** 2
    records = sorted(row["zones"], key=lambda z: z["zone"])
    if (len(names) != row["n_zones"]
            or [r["zone"] for r in records] != list(range(1, len(names) + 1))
            or not np.allclose(areas, [r["area_m2"] for r in records], rtol=0, atol=1e-6)):
        raise ValueError(f"seed {seed}의 구역 번호 또는 면적이 raw와 다릅니다.")
    assignments = [[] for _ in range(row["ahu_final"])]
    for name, record in zip(names, records):
        assignments[record["ahu"]].append(name)
    return floor, zones, assignments


def gin_text(config, folder, assignments):
    """Use the official HVAC bindings with ASCII-safe absolute paths on Windows."""
    text = sg._generate_gin_config("floor_plan.npy", "zone_map.npy", assignments, config)
    paths = {
        "floor_plan_filepath": folder / "floor_plan.npy",
        "zone_map_filepath": folder / "zone_map.npy",
        "weather_csv_path": Path(sg.WEATHER_DIR) / config.weather.weather_csv,
    }
    lines = []
    for line in text.splitlines():
        key = line.partition(" = ")[0]
        if key in paths:
            line = f"{key} = {json.dumps(paths.pop(key).as_posix())}"
        lines.append(line)
    if paths:
        raise ValueError(f"GIN 경로 설정을 찾지 못했습니다: {list(paths)}")
    return "\n".join(lines) + "\n"


def create_scenarios(seed, weather, *, construction="medium_concrete", materials=None,
                     output_dir=OUTPUT, overwrite=False, thermal_csv=None):
    """Generate one or more weather cases for the same building. Return GIN paths."""
    if type(seed) is not int:
        raise ValueError("seed는 정수로 입력하세요.")
    presets = [weather] if isinstance(weather, str) else weather
    if not isinstance(presets, list) or not presets:
        raise ValueError("weather에 기후 프리셋을 한 개 이상 지정하세요.")
    available = sg.list_weather_presets()
    for name in presets:
        if name not in available:
            raise ValueError(f"알 수 없는 기후 {name}. --list-weather로 목록을 확인하세요.")
    base = Path(output_dir).resolve()
    targets = {name: base / f"seed_{seed}" / name for name in presets}
    for folder in targets.values():
        if folder.exists() and not overwrite:
            raise FileExistsError(f"이미 존재합니다: {folder} (--output-dir 또는 --overwrite 사용)")

    manual = {} if materials is None else materials
    if not isinstance(manual, dict):
        raise ValueError("materials는 YAML 매핑이어야 합니다.")
    study = load_study_materials(thermal_csv).get(seed, {})
    props = resolve_materials(construction, {**study, **manual})
    applied = [key for key in study if key not in manual]
    sources = (
        f"# Study fields (seed {seed}): {', '.join(applied) or 'none'}\n"
        f"# Manual fields: {', '.join(sorted(manual)) or 'none'}\n"
    )
    row = load_building(seed)
    floor_config = sg.FloorPlanConfig(
        building_shape="composite", composite_style="architectural",
        **{key: row[key] for key in FLOOR_KEYS},
    )
    floor, zones, assignments = reconstruct(row, floor_config)
    paths = []
    for name, folder in targets.items():
        climate = sg.load_weather_config(str(Path(sg.WEATHER_DIR) / f"{name}.yaml"))
        config = sg.ScenarioConfig(
            name=f"seed_{seed}/{name}", seed=seed, output_base_dir=base.as_posix(),
            floor_plan=floor_config, weather=climate, write_metrics_dir=False,
            ahu=sg.AHUConfig(num_ahus=row["num_ahus_cfg"], max_zones_per_ahu=10),
            simulation=sg.SimulationConfig(start_timestamp=climate.start_timestamp,
                                           occupants_per_zone=row["occupants_per_zone"]),
            construction=construction, materials=props,
        )
        gin = gin_text(config, folder, assignments)
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as temp:
            stage = Path(temp)
            np.save(stage / "floor_plan.npy", floor)
            np.save(stage / "zone_map.npy", zones)
            (stage / "config.yaml").write_text(sources + yaml.safe_dump(asdict(config)), encoding="utf-8")
            (stage / "config.gin").write_text(gin, encoding="utf-8")
            folder.mkdir(exist_ok=overwrite)
            for path in stage.iterdir():
                path.replace(folder / path.name)
        paths.append(folder / "config.gin")
    return paths


def main():
    parser = argparse.ArgumentParser(description="raw 건물과 실측 기후로 Smart Buildings 시나리오 생성")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "scenario.yaml")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--list-seeds", type=int, nargs=2, metavar=("START", "END"),
                        help="범위 양 끝을 포함해 건물 규모와 구역 검사 결과 표시")
    parser.add_argument("--weather", nargs="+", metavar="PRESET")
    parser.add_argument("--list-weather", action="store_true")
    parser.add_argument("--construction", choices=sorted(sg.CONSTRUCTIONS))
    parser.add_argument("--thermal-csv", type=Path, help="연구 물성 파일 thermal_selection.csv 경로")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--overwrite", action="store_true", help="기존 시나리오 파일 4개 교체")
    args = parser.parse_args()
    if args.list_weather:
        print("\n".join(sorted(sg.list_recorded_weather_presets())))
        return
    try:
        if args.list_seeds:
            rows = query_raw(*args.list_seeds)
            if not rows:
                raise ValueError("해당 범위에 건물이 없습니다. 100000~104999 중 선택하세요.")
            study = load_study_materials(args.thermal_csv)
            print("seed    floors  zones  AHUs  min_m2  연구 물성  상태")
            for row in rows:
                status = "면적 미달" if not row["zone_check_pass"] else "면적 통과"
                if row["predict_solver_fail"]:
                    status += " (수치 해석 경고)"
                print(f"{row['seed']}  {row['num_floors']:6}  {row['n_zones']:5}  "
                      f"{row['ahu_final']:4}  {row['zone_area_min_m2']:6.2f}  "
                      f"{'있음' if row['seed'] in study else '없음'}       {status}")
            return
        settings = yaml.safe_load(args.config.read_text(encoding="utf-8-sig"))
        if not isinstance(settings, dict):
            raise ValueError("설정 파일은 YAML 매핑이어야 합니다.")
        for key in settings:
            if key not in ("seed", "weather", "construction", "materials"):
                raise ValueError(f"알 수 없는 설정: {key}")
        for key in ("seed", "weather", "construction"):
            if getattr(args, key) is not None:
                settings[key] = getattr(args, key)
        if "seed" not in settings or "weather" not in settings:
            raise ValueError("seed와 weather를 입력하세요.")
        if settings.get("materials") is None:
            settings["materials"] = {}
        overrides = settings["materials"]
        if not isinstance(overrides, dict):
            raise ValueError("materials는 YAML 매핑이어야 합니다.")
        for item in args.set:
            key, _, value = item.partition("=")
            overrides[key.strip()] = float(value)
        paths = create_scenarios(**settings, output_dir=args.output_dir, overwrite=args.overwrite,
                                 thermal_csv=args.thermal_csv)
        for path in paths:
            print(f"생성 완료  {path}")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
