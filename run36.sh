#!/usr/bin/env bash
# Manual, isolated research only. Never invoked by an existing workflow.
set -euo pipefail
cd "$(dirname "$0")"
python test_study36.py
python tests/test_h4_parent32.py
python check36.py
if [[ "${1:-}" != "--annual" ]]; then exit 0; fi
if [[ -e out36 || -e history26.json || -e control.json ]]; then
    echo "Use a clean detached checkout to protect previous results" >&2
    exit 1
fi
python - <<'PY'
from src.okx_tda22_replay import verified_history,base
import json
bars,control=verified_history(base.utc_date(base.START),base.utc_date(base.END))
with open("history26.json","x") as f: json.dump(bars,f)
with open("control.json","x") as f: json.dump(control,f)
PY
python rec28.py
python sources36.py
python scan30.py
python dev28.py
python dev30.py
python dev30.py --weekly
python study36.py
