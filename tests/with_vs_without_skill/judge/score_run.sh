#!/bin/sh
# Build one agent's bindings from a clean build directory and run the judge.
# Usage: PY=<venv python> score_run.sh <run dir> <results dir> <scratch build dir>
set -u
RUN=$1
OUT=$2
BUILD=$3
PY=${PY:-python3}  # Python of the venv that has shiboken6-generator
JUDGE=$(dirname "$0")/judge.py

mkdir -p "$OUT"
rm -rf "$BUILD"
if ! cmake -S "$RUN/bindings" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DPython_EXECUTABLE="$PY" > "$OUT/configure.log" 2>&1; then
    echo "CONFIGURE FAILED" | tee "$OUT/judge.txt"
    exit 2
fi
if ! cmake --build "$BUILD" > "$OUT/build.log" 2>&1; then
    echo "BUILD FAILED" | tee "$OUT/judge.txt"
    exit 3
fi
MOD=$(find "$BUILD" -name 'jobs*.so' -not -name 'libjobs*' | head -1)
if [ -z "$MOD" ]; then
    echo "NO MODULE" | tee "$OUT/judge.txt"
    exit 4
fi
MODDIR=$(dirname "$MOD")
echo "module: $MOD" > "$OUT/judge.txt"
if ! (cd /tmp && PYTHONPATH="$MODDIR" "$PY" -c "import jobs") >> "$OUT/judge.txt" 2>&1; then
    echo "IMPORT FAILED" | tee -a "$OUT/judge.txt"
    exit 5
fi
"$PY" "$JUDGE" --path "$MODDIR" --verbose >> "$OUT/judge.txt" 2>&1
STATUS=$?
grep -E '^(normal_use|misuse|RESULT):' "$OUT/judge.txt"
exit $STATUS
