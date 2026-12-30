"""Check imports and exercise a fresh, temporary scenario on the current host."""

import argparse
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MPLBACKEND", "Agg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thermal-csv", type=Path, help="Path to thermal_selection.csv")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("Activate the sb-research Python 3.12 environment first.")

    import cv2
    import numba
    import numpy
    import scipy
    from experiment import PROJECT, checkpoint, dashboard, scenario
    from experiment.evaluate import official, policy_class
    from simulation_example import simulate

    if not Path(official.__file__).resolve().is_relative_to(PROJECT.resolve()):
        parser.error("The simulator was loaded from outside neurips-2026-smart-buildings.")
    print("Python", sys.version.split()[0], "NumPy", numpy.__version__, "Numba", numba.__version__,
          "SciPy", scipy.__version__, "OpenCV", cv2.__version__)
    print("Simulator", official.__file__)
    for name in ("eco_pi", "online_critical_pi"):
        print("Policy", policy_class(name).__module__)

    with TemporaryDirectory() as tmp:
        gin, = scenario.create_scenarios(100425, "atlanta_1", output_dir=tmp,
                                         thermal_csv=args.thermal_csv)
        rooms = [f"room_{i}" for i in range(1, 61)]
        plan = dashboard.load_plan(Path(tmp) / "seed_100425/atlanta_1/eco_pi", rooms, root=Path(tmp))
        if not plan or [len(f["rooms"]) for f in plan] != [29, 31]:
            raise RuntimeError("Unexpected floor plan for seed_100425.")
        step, = simulate(gin.parent, policy_name="online_critical_pi", steps=1)
        if not math.isfinite(step["reward"]):
            raise RuntimeError("Invalid reward.")
        print("OK: seed_100425/atlanta_1, 60 rooms, 1 step, reward", step["reward"])


if __name__ == "__main__":
    main()
