"""Verify that the dashboard never exposes uncommitted records."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiment.dashboard import inventory, resolve_case, rows_at, series, export_page, room_series
from experiment.floorplan import geometry


class DashboardTests(unittest.TestCase):
    def test_comfort_uses_start_update_then_reward_windows(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps({
                "vav_zones": {"VAV_1": ["room_1", "room_2"]}
            }))
            (root / "observations.csv").write_text(
                "obs_id,VAV_1_zone_air_heating_temperature_setpoint_sensor,"
                "VAV_1_zone_air_cooling_temperature_setpoint_sensor\n"
                "0,294,297\n1,289,298\n2,294,297\n"
            )
            (root / "zones.csv").write_text(
                "step,zone,temp_before_k,temp_after_k,heating_setpoint_k,cooling_setpoint_k\n"
                "0,room_2,293,294,294,297\n0,room_1,293,294,294,297\n"
                "1,room_1,294,295,294,297\n1,room_2,294,295,289,298\n"
                "2,partial"
            )
            day, night = (20.85, 23.85), (15.85, 24.85)
            self.assertEqual(room_series(root, 2)["comfort"],
                             [night, day, {"room_1": day, "room_2": night}])
            self.assertEqual(room_series(root, 1)["comfort"], [night, day])

    def test_stacked_floors_preserve_zone_numbers_and_door_openings(self):
        import numpy as np
        upper = np.array([[1, 1, 1, 1, 1], [1, 0, 1, 0, 1], [1, 1, 1, 1, 1]])
        lower = np.array([[1, 1, 1, 1, 1], [1, 0, 0, 0, 1], [1, 1, 1, 1, 1]])
        zones = np.vstack([upper, [2]*5, lower])
        floor = zones.copy()
        floor[1, 2] = 0
        names = ["room_3", "room_2", "room_1"]
        plans = geometry(floor, zones, names)
        self.assertEqual([[r["name"] for r in f["rooms"]] for f in plans],
                         [["room_1", "room_2"], ["room_3"]])
        self.assertNotIn("M2 1", plans[0]["walls"])
        self.assertIn("M2 1", geometry(zones, zones, names)[0]["walls"])
        self.assertIsNone(geometry(floor, zones, names[:-1]))
        self.assertIsNone(geometry(floor[:-1], zones, names))

    def test_rooms_match_names_and_both_states_with_uncommitted_tail(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(room_series(root, 2))
            path = root / "zones.csv"
            path.write_text(
                "step,zone,temp_before_k,temp_after_k\n"
                "0,room_10,273.15,293.15\n0,room_2,272.15,294.15\n"
                "1,room_2,294.15,294.789\n1,room_10,293.16,293.17\n"
                "2,partial"
            )
            result = room_series(root, 2)
            self.assertEqual(result["comfort"], [None, None, None])
            self.assertEqual(result["names"], ["room_2", "room_10"])
            self.assertEqual(result["frames"], [
                [(-100, 0), (2100, 2000)], [(2100, 2001), (2164, 2002)]
            ])
            path.write_text(path.read_text().replace("1,room_10", "1,room_2"))
            with self.assertRaises(ValueError):
                room_series(root, 2)

    def test_snapshot_and_incomplete_tail(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "batch_demo" / "seed_10"
            dst = base / "atlanta_1" / "eco_pi"
            dst.mkdir(parents=True)
            plan = {"scenarios": {name: {"steps": 4} for name in ("atlanta_1", "denver_1")}}
            (base / "batch.json").write_text(json.dumps(plan))
            (dst / "manifest.json").write_text("{}")
            (dst / "checkpoint-000000000002.bin").touch()
            (dst / "transitions.csv").write_text(
                "step,timestamp_before,mean_temp_before_k,mean_temp_after_k,outside_air_k,"
                "electricity_kwh,natural_gas_kwh,reward,occupancy,occupied_violation_zone_minutes,timestamp_after\n"
                "0,2023-01-01T06:00,293,294,270,1,2,-0.05,0,0,2023-01-01T06:05\n"
                "1,2023-01-01T06:05,294,295,271,3,1,-0.07,1,5,2023-01-01T06:10\n"
                "2,partial"
            )
            cases = inventory(root)["groups"][0]["cases"]
            self.assertEqual([c["saved"] for c in cases], [2, 0])
            self.assertFalse(cases[0]["done"])
            self.assertEqual(series(dst, 2)[-1][6], -0.07)
            self.assertEqual(series(dst, 2)[-1][10], "2023-01-01T06:10")
            (dst / "zones.csv").write_text(
                "step,zone,temp_before_k,temp_after_k\n0,room_1,293,294\n1,room_1,294,295\n")
            export_page(root / "report.html", root)
            html = (root / "report.html").read_text(encoding="utf-8")
            self.assertIn('"packed":', html)
            self.assertIn('"packedRooms":', html)
            self.assertNotIn("/*DATA*/", html)
            self.assertNotIn("/*SCRIPT*/", html)
            query = dict(run=["batch_demo"], building=["seed_10"], name=["atlanta_1"], policy=["eco_pi"])
            self.assertEqual(resolve_case(query, root), (dst.resolve(), 2))
            for bad in ("..", "../x", "C:/x"):
                with self.assertRaises(ValueError):
                    resolve_case(dict(query, run=[bad]), root)

    def test_seek_returns_every_row_of_selected_step(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "zones.csv"
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["step", "zone"])
                for step in range(500):
                    for zone in range(60):
                        writer.writerow([step, f"room, {zone}"])
            for index in (0, 49, 137, 250, 499):
                records = rows_at(path, index)
                self.assertEqual([r["zone"] for r in records], [f"room, {i}" for i in range(60)])
                self.assertEqual({r["step"] for r in records}, {index})
            self.assertEqual(len(rows_at(path, 498, 499)), 120)
