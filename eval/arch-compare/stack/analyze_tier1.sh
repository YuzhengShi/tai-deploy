#!/usr/bin/env bash
# The analysis of the COUNTED tier-1 runs with the FROZEN scripts, in one command, after the last tier-1 block (2b and Q). Run in WSL. It reads the records and writes only into
# ~/tai-arch/analysis/tier1-STAMP/ (never into the results directory):
#
#   analyze_tier1.sh [--boot N]     arch_static.py (what each architecture is made of; the docker stats of the runs) -> static.json
#                                   arch_analyze.py results/arch-main.jsonl --tag main --tier 1 (rules, quality, cost, latency, the 2x2, the course-scale conversion) with the frozen defaults
#                                   (seed 20261201, 10,000 bootstrap draws unless --boot says otherwise: --boot is for a quick look, never for the numbers of the report), the frozen prices
#                                   reconcile_calls.py of every model in the file (the records against the gateway log; reads only)
#                                   the sha256 of the records file the analysis read
#
# Never while a block runs: the bootstrap takes the laptop's CPU, and the local model's seconds would stretch (criteria, limitation 20). Prints no key and no student data.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
H="$HERE/../harness"
RES="$W/results"
BOOT=10000
[ "${1:-}" = "--boot" ] && BOOT="${2:?--boot needs a number}"
pgrep -f "arch_run.py run" >/dev/null 2>&1 && { echo "a batch of the runner is running: the analysis waits (it would stretch the batch's seconds)"; exit 1; }
[ -s "$RES/arch-main.jsonl" ] || { echo "no counted runs in $RES/arch-main.jsonl"; exit 1; }
OUT="$W/analysis/tier1-$(date -u +%Y%m%d-%H%M)"
mkdir -p "$OUT"
echo "output: $OUT"
echo "records: $(sha256sum "$RES/arch-main.jsonl")" | tee "$OUT/records.sha256"
STATS=()
[ -s "$RES/stats-main.jsonl" ] && STATS=(--stats "$RES/stats-main.jsonl")
# the price list the analysis reads: the frozen one, plus an entry for the cell 2b ("bmax" is GLM-5.4 at the same list price as "b": arch_run.run_cost gives it b's prices; the analysis looks prices up by the model alias and
# would otherwise price 2b at zero). The frozen file is not touched; the derived one is kept beside the outputs and named in the report.
python3 -B - "$W/prices.json" "$OUT/prices.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1], encoding="utf-8"))
if "bmax" not in p and "b" in p:
    p["bmax"] = dict(p["b"])
json.dump(p, open(sys.argv[2], "w", encoding="utf-8"), indent=1, sort_keys=True)
PY
echo "prices for the analysis: $OUT/prices.json (the frozen list plus bmax = b)"
( cd "$H" && python3 -B arch_static.py --results "$RES/arch-main.jsonl" "${STATS[@]}" --out "$OUT/static.json" ) > "$OUT/static.log" 2>&1 && echo "static.json written" || { echo "arch_static.py failed: see $OUT/static.log"; tail -n 5 "$OUT/static.log"; }
( cd "$H" && python3 -B arch_analyze.py "$RES/arch-main.jsonl" --tag main --tier 1 --prices "$OUT/prices.json" --a3-tools 32 --static "$OUT/static.json" --boot "$BOOT" --out "$OUT/analysis" --json "$OUT/analysis.json" --quiet ) > "$OUT/analyze.log" 2>&1 \
  && echo "analysis written: $OUT/analysis (report.txt and the csv and svg files)" || { echo "arch_analyze.py failed: see $OUT/analyze.log"; tail -n 8 "$OUT/analyze.log"; }
for m in $(python3 -B - "$RES/arch-main.jsonl" <<'PY'
import json, sys
seen = []
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    a = r.get("model_alias")
    if a and r.get("kind") != "env" and a not in seen:
        seen.append(a)
print(" ".join(seen))
PY
); do
  ( cd "$H" && python3 -B reconcile_calls.py "$RES/arch-main.jsonl" --model "$m" --out "$OUT/reconcile-$m.txt" > /dev/null ) && echo "reconciliation of $m: $OUT/reconcile-$m.txt"
done
echo "done: $OUT"
