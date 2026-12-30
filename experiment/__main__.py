"""Run a stage of a local policy experiment."""

import argparse
import os
import subprocess
import sys
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

from . import ROOT


def main():
    parser = argparse.ArgumentParser(prog="python -m experiment")
    parser.add_argument("stage", choices=["scenario", "evaluate", "batch", "analyze", "dashboard"])
    stage = parser.parse_args(sys.argv[1:2]).stage
    if stage not in ("analyze", "dashboard") and not find_spec("gin"):
        simulator = Path(sys.prefix) / "envs" / "sb-research" / "python.exe"
        if not simulator.is_file():
            parser.error("Smart Buildings 시뮬레이터가 설치된 환경에서 실행하세요.")
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), env.get("PYTHONPATH")]))
        child = subprocess.Popen([str(simulator), "-m", "experiment", *sys.argv[1:]], env=env)
        try:
            sys.exit(child.wait())
        except KeyboardInterrupt:
            # The console sent Ctrl+C to both processes. Let the child finish saving.
            sys.exit(child.wait())
    sys.argv = [f"python -m experiment {stage}", *sys.argv[2:]]
    import_module(f"experiment.{stage}").main()


if __name__ == "__main__":
    main()
