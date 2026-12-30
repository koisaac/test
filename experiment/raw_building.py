"""Read the original building and zone tables, including from conda base."""

import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "raw"
FLOOR_KEYS = ("width", "height", "num_floors", "min_room_size", "max_room_size",
              "shape_ratio", "composite_coverage")
COLUMNS = ["seed", *FLOOR_KEYS, "num_ahus_cfg", "ahu_final", "occupants_per_zone",
           "n_zones", "zone_check_pass", "zone_area_min_m2", "predict_solver_fail",
           "floor_plan_sha", "zone_map_sha", "footprint_sha"]


def read_tables(seed, end=None):
    import pyarrow.parquet as pq

    tables = sorted(RAW.glob("seed_*/buildings_*.parquet"))
    if not tables:
        raise FileNotFoundError(f"건물 테이블을 찾을 수 없습니다: {RAW}")
    if end is not None:
        filters = [("seed", ">=", seed), ("seed", "<=", end)]
        columns = ["seed", "num_floors", "n_zones", "ahu_final", "zone_area_min_m2",
                   "zone_check_pass", "predict_solver_fail"]
        return [row for table in tables
                for row in pq.read_table(table, columns=columns, filters=filters).to_pylist()]

    filters = [("seed", "=", seed)]
    for table in tables:
        rows = pq.read_table(table, columns=COLUMNS, filters=filters).to_pylist()
        if not rows:
            continue
        building, = rows
        zones = table.with_name(table.name.replace("buildings_", "zones_", 1))
        building["zones"] = pq.read_table(
            zones, columns=["zone", "area_m2", "ahu"], filters=filters
        ).to_pylist()
        building["mask"] = str(table.parent / "masks" / f"{seed}.npz")
        return building
    return None


def query_raw(*seeds):
    if find_spec("pyarrow"):
        return read_tables(*seeds)
    # This workstation has PyArrow in base and the simulator in sb-research.
    envs = Path(sys.prefix).parent
    base = envs.parent / "python.exe"
    if envs.name != "envs" or not base.is_file():
        raise ValueError("현재 Python 환경에 pyarrow를 설치해 주세요.")
    result = subprocess.run([str(base), __file__, *map(str, seeds)], stdout=subprocess.PIPE)
    if result.returncode:
        raise ValueError("Parquet 읽기 실패. pyarrow와 raw 파일을 확인하세요.")
    return json.loads(result.stdout)


def load_building(seed):
    row = query_raw(seed)
    if row is None:
        raise ValueError(f"raw에 seed {seed}가 없습니다. 범위는 100000~104999입니다.")
    return row


if __name__ == "__main__":
    print(json.dumps(read_tables(*map(int, sys.argv[1:]))))
