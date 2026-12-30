"""Run with the sb-research Python interpreter."""

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import yaml

from experiment import scenario as m


class ScenarioTests(unittest.TestCase):
    def test_study_materials_and_manual_priority(self):
        expected = {
            "exterior_cv_conductivity": 0.3397, "exterior_cv_density": 589.2517,
            "exterior_cv_heat_capacity": 977.406, "interior_mass_cv_density": 10.1722,
            "interior_wall_cv_conductivity": 0.5017, "interior_wall_cv_density": 571.9579,
        }
        with TemporaryDirectory() as tmp:
            auto, = m.create_scenarios(100062, "atlanta_1", output_dir=tmp)
            settings = Path(tmp) / "input.yaml"
            settings.write_text(
                "seed: 100062\nweather: denver_6\nmaterials:\n"
                "  exterior_cv_conductivity: 0.20\n  exterior_cv_density: 900\n",
                encoding="utf-8",
            )
            with patch("sys.argv", ["make_scenario.py", "--config", str(settings),
                                    "--output-dir", tmp, "--set", "exterior_cv_density=850"]):
                m.main()
            manual = auto.parent.parent / "denver_6" / "config.gin"
            changed = dict(expected, exterior_cv_conductivity=0.20, exterior_cv_density=850.0)
            for path, values in [(auto, expected), (manual, changed)]:
                gin = path.read_text(encoding="utf-8")
                props = yaml.safe_load(path.with_name("config.yaml").read_text(encoding="utf-8"))["materials"]
                for key, value in values.items():
                    self.assertEqual(props[key], value)
                    self.assertIn(f"{key} = {value}\n", gin)
                self.assertEqual(props["interior_cv_density"], 1.2)

    def test_preset_and_validation(self):
        props = m.resolve_materials("heavy_masonry", {"exterior_cv_conductivity": 0.17})
        self.assertEqual(props.exterior_cv_density, 2400)
        self.assertEqual(props.exterior_cv_conductivity, 0.17)
        self.assertEqual(m.sg.CONSTRUCTIONS["heavy_masonry"].exterior_cv_conductivity, 0.15)
        for bad in (0, -1, "low", True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                m.resolve_materials("medium_concrete", {"interior_cv_density": bad})
        with self.assertRaises(ValueError):
            m.resolve_materials("medium_concrete", {"typo": 1})
        with self.assertRaises(ValueError):
            m.create_scenarios(100000, "../atlanta_1")

    def test_invalid_seed_or_zone(self):
        with TemporaryDirectory() as tmp:
            for seed in (99999, 100001):
                with self.assertRaisesRegex(ValueError, str(seed)):
                    m.create_scenarios(seed, "atlanta_1", output_dir=tmp)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_yaml_cli_and_two_climates(self):
        with TemporaryDirectory() as tmp:
            settings = Path(tmp) / "input.yaml"
            settings.write_text(
                "seed: 100000\nweather: [phoenix_5, minneapolis_1]\n"
                "construction: light_steel_frame\nmaterials:\n"
                "  exterior_cv_density: 800\n  interior_wall_cv_heat_capacity: 930\n",
                encoding="utf-8",
            )
            with patch("sys.argv", ["make_scenario.py", "--config", str(settings),
                                    "--output-dir", tmp, "--set", "exterior_cv_density=850"]):
                m.main()
            for weather in ["phoenix_5", "minneapolis_1"]:
                folder = Path(tmp) / "seed_100000" / weather
                config = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
                gin = (folder / "config.gin").read_text(encoding="utf-8")
                preset = m.sg.load_weather_config(weather)
                self.assertEqual(config["simulation"]["start_timestamp"], preset.start_timestamp)
                self.assertEqual(config["simulation"]["occupants_per_zone"], 2)
                self.assertIn(f"start_timestamp = '{preset.start_timestamp}'", gin)
                self.assertIn(json.dumps((Path(m.sg.WEATHER_DIR) / preset.weather_csv).as_posix()), gin)
                props = config["materials"]
                self.assertEqual(props["exterior_cv_density"], 850)
                self.assertEqual(props["interior_wall_cv_heat_capacity"], 930)
                self.assertEqual(props["exterior_cv_conductivity"], 0.30)
                for key, value in props.items():
                    self.assertIn(f"{key} = {value}\n", gin)
                for filename, expected in (("floor_plan", "b2fcf451d482a948"),
                                           ("zone_map", "634cdd000ed2a767")):
                    array = np.load(folder / (filename + ".npy"))
                    self.assertEqual(hashlib.sha256(array.tobytes()).hexdigest()[:16], expected)
            with self.assertRaises(FileExistsError):
                m.create_scenarios(100000, "phoenix_5", output_dir=tmp)

    def test_second_shard_and_rectangular_fallback(self):
        with TemporaryDirectory() as tmp:
            path, = m.create_scenarios(101001, "denver_6", output_dir=tmp)
            gin = path.read_text(encoding="utf-8")
            self.assertIn("ahu_8_rooms =", gin)
            self.assertIn("'room_75'", gin)
            self.assertIn("exterior_cv_conductivity = 0.21", gin)


if __name__ == "__main__":
    unittest.main()
