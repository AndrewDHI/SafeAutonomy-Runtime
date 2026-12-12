#!/bin/sh
set -eu
suite=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
target=$(CDPATH= cd -- "${SAFEAUTONOMY_V4_ROOT:-$suite/..}" && pwd -P)
export SAFEAUTONOMY_V4_ROOT="$target"
export PYTHONPATH="$target/10_RUNTIME/python/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s "$suite/python"
for test_file in "$suite"/*_smoke.mjs; do
    node "$test_file"
done
