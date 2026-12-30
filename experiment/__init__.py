"""Project paths and access to the local Smart Buildings simulator."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "neurips-2026-smart-buildings"
sys.path.insert(0, str(PROJECT))
