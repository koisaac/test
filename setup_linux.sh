#!/bin/sh
# Create a new environment without modifying an existing Conda environment.
set -eu
CDPATH='' cd -P "$(dirname "$0")"
if ! command -v conda >/dev/null 2>&1; then
    echo "Conda is required. Run this script from a shell with conda on PATH." >&2
    exit 1
fi
conda env create --file environment.yml
conda run --no-capture-output -n sb-research python -m pip check
conda run --no-capture-output -n sb-research python environment/check.py "$@"
