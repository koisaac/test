"""Read-only dashboard and portable HTML viewer with optional simulation floor plans."""

import argparse
import base64
import csv
from datetime import datetime
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import groupby, islice
import json
import math
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import ROOT, snapshot_files
from .analyze import _value
from .floorplan import load_plan

ASSETS = Path(__file__).with_name("dashboard_ui")
RESULTS = ROOT / "results"
METRICS = ("avg_reward", "total_reward", "total_energy_kwh", "electricity_kwh",
           "natural_gas_kwh", "avg_zone_temp", "occupied_violation_zone_minutes",
           "avg_occupancy", "avg_policy_ms", "total_normalized_energy_cost",
           "total_normalized_productivity_regret", "total_normalized_carbon_emission")


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def number(value, digits=6):
    try:
        n = float(value)
        return round(n, digits) if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def inventory(root=RESULTS):
    """Discover completed and checkpointed policies, including planned weather slots."""
    groups = {}
    for marker in ("summary.json", "manifest.json"):
        for file in root.glob(f"*/*/*/*/{marker}"):
            run, building, scenario, policy, _ = file.relative_to(root).parts
            groups.setdefault((run, building, policy), set()).add(scenario)
    data = []
    for run, building, policy in sorted(groups, reverse=True):
        base = root / run / building
        plan = read_json(base / "batch.json").get("scenarios", {})
        names = groups[run, building, policy] | set(plan)
        cases = []
        for name in sorted(names):
            folder = base / name / policy
            if not folder.resolve().is_relative_to(base.resolve()) or Path(name).name != name or name == "..":
                continue
            summary = read_json(folder / "summary.json")
            saved = summary.get("total_steps") if summary else snapshot_files.saved_steps(folder)
            size = plan.get(name, {}).get("steps") or summary.get("requested_steps") or saved
            available = bool(saved and (folder / "transitions.csv").exists())
            match = re.fullmatch(r"(.+)_(\d+)", name)
            city, period = (match[1], int(match[2])) if match else (name, 1)
            meta = read_json(folder / "manifest.json")
            cases.append(dict(name=name, city=city, period=period, saved=saved, size=size,
                              done=bool(summary), available=available,
                              start=meta.get("start_timestamp"), interval=meta.get("time_step_sec"),
                              **{k: number(summary.get(k), 10) for k in METRICS}))
        cases.sort(key=lambda item: (item["period"], item["city"]))
        data.append(dict(run=run, building=building, policy=policy, cases=cases))
    return dict(updated=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), groups=data)


def series(folder, count):
    """Never include uncommitted tail rows from live simulations."""
    modes = {}
    decisions = folder / "decisions.csv"
    if decisions.is_file():
        with decisions.open(encoding="utf-8-sig", newline="") as stream:
            for r in islice(csv.DictReader(stream), count):
                modes[int(r["step"])] = r.get("mode")
    points = []
    with (folder / "transitions.csv").open(encoding="utf-8-sig", newline="") as stream:
        for step, r in enumerate(islice(csv.DictReader(stream), count)):
            if int(r["step"]) != step:
                raise ValueError("스텝 기록이 연속적이지 않습니다.")
            points.append([r["timestamp_before"][:16], number(r["mean_temp_before_k"]),
                           number(r["mean_temp_after_k"]), number(r["outside_air_k"]),
                           number(r["electricity_kwh"]), number(r["natural_gas_kwh"]),
                           number(r["reward"], 10), number(r["occupancy"]),
                           number(r["occupied_violation_zone_minutes"]), modes.get(step),
                           r.get("timestamp_after", "")[:16]])
    if len(points) != count:
        raise ValueError("스텝 로그가 저장된 길이보다 짧습니다.")
    return points


def _comfort_pair(low, high):
    low, high = number(low), number(high)
    if low is None or high is None or low > high:
        return None
    return round(low - 273.15, 2), round(high - 273.15, 2)


def _comfort_frame(bounds, names):
    """Store a shared window once, preserving room-specific differences."""
    first = bounds.get(names[0])
    if all(bounds.get(name) == first for name in names):
        return first
    return {name: bounds.get(name) for name in names}


def _initial_comfort(folder, names):
    # The first VAV update uses the simulation start time. Observation 0 still
    # holds constructor defaults, while observation 1 contains this update.
    path = folder / "observations.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        observation = next(islice(csv.DictReader(stream), 1, 2), {})
    if observation.get("obs_id") != "1":
        return None
    bounds = {}
    for vav, zones in read_json(folder / "manifest.json").get("vav_zones", {}).items():
        pair = _comfort_pair(observation.get(vav + "_zone_air_heating_temperature_setpoint_sensor"),
                             observation.get(vav + "_zone_air_cooling_temperature_setpoint_sensor"))
        for name in zones:
            bounds[name] = pair
    return _comfort_frame(bounds, names)


def room_series(folder, count):
    """Store both measured states per step as integer hundredths of a degree Celsius."""
    path = folder / "zones.csv"
    if not path.is_file() or not count:
        return None

    def temperature(value):
        kelvin = float(value) if value else math.nan
        return round((kelvin - 273.15) * 100) if math.isfinite(kelvin) else None

    names, frames, comfort = [], [], []
    pairs = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader([stream.readline()]), [])
        step, zone, before, after = [header.index(k) for k in
                                     ("step", "zone", "temp_before_k", "temp_after_k")]
        # The generated logs use one line per record. Skip parsing unrelated fields.
        fields = ("heating_setpoint_k", "cooling_setpoint_k")
        has_bounds = all(k in header for k in fields)
        low, high = (map(header.index, fields) if has_bounds else (0, 0))
        limit = max(step, zone, before, after, low, high) + 1
        rows = (line.split(",", limit) if '"' not in line else next(csv.reader([line]))
                for line in stream)
        for key, records in groupby(rows, key=lambda row: int(row[step])):
            if key >= count:
                break
            if key != len(frames):
                raise ValueError("방별 온도 스텝이 연속적이지 않습니다.")
            rooms = {}
            bounds = {}
            for row in records:
                if row[zone] in rooms:
                    raise ValueError("같은 스텝에 중복된 방이 있습니다.")
                rooms[row[zone]] = (temperature(row[before]), temperature(row[after]))
                if has_bounds:
                    key_pair = row[low], row[high]
                    if key_pair not in pairs:
                        pairs[key_pair] = _comfort_pair(*key_pair)
                    bounds[row[zone]] = pairs[key_pair]
            if not names:
                names = sorted(rooms, key=lambda name: re.sub(
                    r"\d+", lambda m: m[0].zfill(12), name))
                comfort.append(_initial_comfort(folder, names))
            if rooms.keys() != set(names):
                raise ValueError("방별 온도 기록이 불완전합니다.")
            frames.append(list(zip(*(rooms[name] for name in names))))
            # Reward setpoints refer to timestamp_after, which is also the
            # next step's timestamp_before.
            comfort.append(_comfort_frame(bounds, names))
    if len(frames) != count:
        raise ValueError("방별 온도 기록이 저장된 길이보다 짧습니다.")
    return dict(names=names, frames=frames, floors=load_plan(folder, names), comfort=comfort)


def rows_at(path, step, last=None):
    """Seek by numeric first column. Generated log records occupy one line each."""
    if not path.exists():
        return []
    last = step if last is None else last
    with path.open("rb") as stream:
        fields = next(csv.reader([stream.readline().decode("utf-8-sig")]))
        lo, hi = stream.tell(), path.stat().st_size
        while hi - lo > 65536:
            mid = (lo + hi) // 2
            stream.seek(mid)
            stream.readline()
            row = stream.readline()
            if not row or int(row.split(b",", 1)[0]) >= step:
                hi = mid
            else:
                lo = stream.tell()
        stream.seek(lo)
        result = []
        for line in stream:
            key = int(line.split(b",", 1)[0])
            if key > last:
                break
            if key >= step:
                values = next(csv.reader([line.decode("utf-8")]))
                item = dict(zip(fields, map(_value, values), strict=True))
                result.append({k: None if isinstance(v, float) and not math.isfinite(v) else v
                               for k, v in item.items()})
        return result


def step_detail(folder, step):
    data = {key: rows_at(folder / f"{key}.csv", step) for key in
            ("transitions", "actions", "native_actions", "ahus", "vavs", "zones", "decisions")}
    data["observations"] = rows_at(folder / "observations.csv", step, step + 1)
    return data


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")


def page(payload=None):
    template = (ASSETS / "index.html").read_text(encoding="utf-8")
    return (template.replace("/*STYLE*/", (ASSETS / "style.css").read_text(encoding="utf-8"))
            .replace("/*SCRIPT*/", (ASSETS / "app.js").read_text(encoding="utf-8"))
            .replace("/*DATA*/null", encode(payload)))


def pack(data):
    raw = encode(data).encode()
    return base64.b64encode(gzip.compress(raw, compresslevel=1)).decode()


def export_page(output, root=RESULTS):
    data = inventory(root)
    for group in data["groups"]:
        for case in group["cases"]:
            if case["available"]:
                folder = root / group["run"] / group["building"] / case["name"] / group["policy"]
                case["packed"] = pack(series(folder, case["saved"]))
                rooms = room_series(folder, case["saved"])
                if rooms:
                    case["packedRooms"] = pack(rooms)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".html.tmp")
    tmp.write_text(page(data), encoding="utf-8")
    tmp.replace(output)


def resolve_case(query, root=RESULTS):
    keys = [query[k][0] for k in ("run", "building", "name", "policy")]
    if any(Path(k).name != k or k in (".", "..") or ":" in k for k in keys):
        raise ValueError("잘못된 경로입니다.")
    folder = root.joinpath(*keys).resolve()
    if not folder.is_relative_to(root.resolve()) or not (folder / "transitions.csv").is_file():
        raise ValueError("기록을 찾을 수 없습니다.")
    summary = read_json(folder / "summary.json")
    saved = summary["total_steps"] if summary else snapshot_files.saved_steps(folder)
    return folder, saved


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        host = self.headers.get("Host", "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return self.send_error(403)
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        try:
            if url.path == "/":
                return self.respond(page(), "text/html")
            if url.path == "/api/catalog":
                data = inventory()
            elif url.path in ("/api/series", "/api/rooms", "/api/step"):
                folder, saved = resolve_case(query)
                if url.path != "/api/step":
                    reader = room_series if url.path == "/api/rooms" else series
                    data = reader(folder, max(0, min(saved, int(query["count"][0]))))
                else:
                    index = int(query["step"][0])
                    if not 0 <= index < saved:
                        raise ValueError("저장된 스텝 범위를 벗어났습니다.")
                    data = step_detail(folder, index)
            else:
                return self.send_error(404)
            self.respond(encode(data), "application/json")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, KeyError, IndexError, OSError, csv.Error):
            self.respond(encode({"error": "로그를 읽지 못했습니다. 새로고침 후 다시 시도하세요."}),
                         "application/json", 400)

    def respond(self, text, content_type, status=200):
        raw = text.encode()
        self.send_response(status)
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            raw = gzip.compress(raw, compresslevel=1)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description="저장된 빌딩 실험 결과를 브라우저로 확인합니다.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--export", type=Path, help="서버 없이 열 수 있는 HTML 파일 저장")
    args = parser.parse_args()
    if args.export:
        export_page(args.export)
        print(f"대시보드 저장 완료  {args.export.resolve()}")
        return
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        parser.error("해당 포트를 열 수 없습니다. --port 8766 등 다른 포트를 지정하세요.")
    with server:
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"실험 대시보드  {address}   종료 Ctrl+C", flush=True)
        if not args.no_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
