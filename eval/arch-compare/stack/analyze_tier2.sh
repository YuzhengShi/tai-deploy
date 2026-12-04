#!/usr/bin/env bash
# The analysis of the TIER-2 runs with the frozen analysis script in its descriptive mode (--tier 2: counts, cost, latency; no rule is applied, no verdict is given), after the last tier-2 block. Run in WSL.
# It reads ~/tai-arch/results-t2/arch-main.jsonl (the tier-1 file is never touched) and writes only into ~/tai-arch/analysis/tier2-STAMP/:
#
#   analyze_tier2.sh [--boot N]     arch_static.py (what each architecture is made of; the docker stats of the tier-2 runs) -> static.json
#                                   arch_analyze.py results-t2/arch-main.jsonl --tag main --tier 2 with the frozen defaults (seed 20261201, 10,000 bootstrap draws unless --boot says otherwise:
#                                   --boot is for a quick look, never for the numbers of the report) and the frozen price list
#                                   the same call on the records without the long sessions' run attempts -> scenarios/ (scenario turns only: the tier-1 cells have no long session in their medians)
#                                   reconcile_calls.py of every model alias in the file (the records against the gateway log; reads only)
#                                   long_session_curve.py of the file with the gateway log (money and seconds of the long sessions, turn by turn, every model of the file)
#                                   the sha256 of the records file the analysis read, and copies of the gate files and of the blocks' reconciliations (+ their sha256) in gates/
#
# Never while a block runs: the bootstrap takes the laptop's CPU, and the local model's seconds would stretch (criteria, limitation 20). Prints no key and no student data.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
H="$HERE/../harness"
RES="$W/results"
RES2="$W/results-t2"
BOOT=10000
[ "${1:-}" = "--boot" ] && BOOT="${2:?--boot needs a number}"
pgrep -f "arch_run.py run" >/dev/null 2>&1 && { echo "a batch of the runner is running: the analysis waits (it would stretch the batch's seconds)"; exit 1; }
[ -s "$RES2/arch-main.jsonl" ] || { echo "no tier-2 runs in $RES2/arch-main.jsonl"; exit 1; }
OUT="$W/analysis/tier2-$(date -u +%Y%m%d-%H%M)"
mkdir -p "$OUT/gates"
echo "output: $OUT"
echo "records: $(sha256sum "$RES2/arch-main.jsonl")" | tee "$OUT/records.sha256"
STATS=()
[ -s "$RES2/stats-main.jsonl" ] && STATS=(--stats "$RES2/stats-main.jsonl")
( cd "$H" && python3 -B arch_static.py --results "$RES2/arch-main.jsonl" "${STATS[@]}" --out "$OUT/static.json" ) > "$OUT/static.log" 2>&1 && echo "static.json written" || { echo "arch_static.py failed: see $OUT/static.log"; tail -n 5 "$OUT/static.log"; }
STATIC=()
[ -s "$OUT/static.json" ] && STATIC=(--static "$OUT/static.json")
( cd "$H" && python3 -B arch_analyze.py "$RES2/arch-main.jsonl" --tag main --tier 2 --prices "$W/prices.json" --a3-tools 32 "${STATIC[@]}" --boot "$BOOT" --out "$OUT/analysis" --json "$OUT/analysis.json" --quiet ) > "$OUT/analyze.log" 2>&1 \
  && echo "analysis written: $OUT/analysis (report.txt and the csv and svg files)" || { echo "arch_analyze.py failed: see $OUT/analyze.log"; tail -n 8 "$OUT/analyze.log"; }
# the same call on the scenario turns only: the long sessions' run attempts (scenario long_session) are left out of a copy of the records, because the cells of tier 1 have scenario turns only while the tier-2 cells that ran a
# long session carry its 30 turns in their medians (cost, seconds, calls per turn); the cells that ran only the long session are absent from this analysis. Outputs in scenarios/ (records-scenarios.sha256: the sha256 of the filtered copy)
mkdir -p "$OUT/scenarios"
python3 -B - "$RES2/arch-main.jsonl" "$OUT/scenarios/records-scenarios.jsonl" <<'PY'
import json, sys
n_in = n_out = n_drop = 0
with open(sys.argv[1], encoding="utf-8") as f, open(sys.argv[2], "w", encoding="utf-8", newline="\n") as g:
    for line in f:
        if not line.strip():
            continue
        n_in += 1
        r = json.loads(line)
        if r.get("kind") != "env" and r.get("scenario") == "long_session":
            n_drop += 1
            continue
        g.write(line if line.endswith("\n") else line + "\n")
        n_out += 1
print("scenario-only records: %d lines read, %d long_session run attempts left out, %d lines written" % (n_in, n_drop, n_out))
PY
sha256sum "$OUT/scenarios/records-scenarios.jsonl" | cut -c1-64 > "$OUT/scenarios/records-scenarios.sha256"
( cd "$H" && python3 -B arch_analyze.py "$OUT/scenarios/records-scenarios.jsonl" --tag main --tier 2 --prices "$W/prices.json" --a3-tools 32 "${STATIC[@]}" --boot "$BOOT" --out "$OUT/scenarios/analysis" --json "$OUT/scenarios/analysis.json" --quiet ) > "$OUT/scenarios/analyze.log" 2>&1 \
  && echo "scenario-only analysis written: $OUT/scenarios/analysis" || { echo "arch_analyze.py failed on the scenario-only records: see $OUT/scenarios/analyze.log"; tail -n 8 "$OUT/scenarios/analyze.log"; }
for m in $(python3 -B - "$RES2/arch-main.jsonl" <<'PY'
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
  ( cd "$H" && python3 -B reconcile_calls.py "$RES2/arch-main.jsonl" --model "$m" --gateway "$W/logs/gateway.jsonl" --prices "$W/prices.json" --out "$OUT/reconcile-$m.txt" > /dev/null ) && echo "reconciliation of $m: $OUT/reconcile-$m.txt"
done
( cd "$H" && python3 -B long_session_curve.py "$RES2/arch-main.jsonl" --prices "$W/prices.json" --gateway "$W/logs/gateway.jsonl" --out "$OUT/long-session.txt" > /dev/null ) && echo "long session curves (every model of the file): $OUT/long-session.txt" || echo "long_session_curve.py failed"
cp -p "$RES"/gate-t2-after-*.txt "$RES"/reconcile-t2-after-*.txt "$OUT/gates/" 2>/dev/null
( cd "$OUT/gates" && sha256sum * > ../gates.sha256 ) && echo "gate files and block reconciliations copied: $OUT/gates ($(ls "$OUT/gates" | wc -l) files)"
echo "done: $OUT"
