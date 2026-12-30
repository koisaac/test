#!/bin/sh
# Forward local port 8766 to this server's 127.0.0.1:8765 over SSH.
set -eu
CDPATH='' cd -P "$(dirname "$0")"
export MPLBACKEND=Agg
set -- -m experiment dashboard --no-browser "$@"
if [ "${CONDA_DEFAULT_ENV:-}" = "sb-research" ]; then
    exec python "$@"
elif command -v conda >/dev/null 2>&1; then
    exec conda run --no-capture-output -n sb-research python "$@"
else
    exec python3 "$@"
fi
