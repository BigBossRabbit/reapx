#!/bin/bash
# run_smoke.sh — run the Hermes-free test battery for reapx.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

echo "[run_smoke] reapx repo: $REPO_DIR"

if ! python3 -c "import jinja2, yaml" >/dev/null 2>&1; then
    echo "[run_smoke] Installing requirements.txt ..."
    python3 -m pip install -r requirements.txt
else
    echo "[run_smoke] Runtime deps already installed; skipping pip install."
fi

for t in test_paths test_sources test_path_guard test_plugin_surface \
         test_llm_fallback test_settings test_ledger test_grep_gate; do
    echo "[run_smoke] == $t"
    python3 "tests/$t.py"
done
echo "[run_smoke] all Hermes-free tests passed"
