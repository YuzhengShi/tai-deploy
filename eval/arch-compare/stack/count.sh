#!/usr/bin/env bash
# The COUNTED runs of the architecture comparison on the hosted models (design 8, criteria section 4). Run in WSL, only after the freeze (design 8.4): every step first checks that what is
# frozen is as it was frozen and that the gateway's copies are the repository's, and refuses to start otherwise.
#
#   count.sh guard                 restart the gateway (so that its copies of config.yaml, arch_callbacks.py and arch_canon.py are the repository's, without request capture), then check the freeze
#                                  (harness/arch_freeze.py check --wsl), the gateway's copies and the price list; exit 0 only when all hold
#   count.sh h [--resume]          tier 1 on H: A0 x s4 (10), A1 (70), A3 (70) = 150 runs, one at a time, list-price estimate capped at $COUNT_BUDGET_H (default 5)
#   count.sh b [--resume]          tier 1 on B: A1 (70), A3 (70) = 140 runs, capped at $COUNT_BUDGET_B (default 25)
#   count.sh bmax [ARGS...]        the optional cell 2b (A3 x B at effort max), ONLY when the owner has decided it (D15): ARGS go to the runner (for example --only s4_deadline_grade,s6_code_review,
#                                  s9b_run_code_2turns --n 10), capped at $COUNT_BUDGET_BMAX (default 25)
#   count.sh summary               seconds, tokens, money and validity of every attempt so far, per run and per cell (harness/pilot_summary.py: it prints no outcome)
#
# Results: ~/tai-arch/results/arch-main.jsonl (tag main). A refused or halted batch is resumed with --resume once the answer that stopped it has been looked at (the halted attempt is not a try).
# Money is a LIST-PRICE ESTIMATE (the Coding Plan is not billed per token). Each step prints its start and end in UTC: that is what the owner reads the live gateway's log against.
# The runner stops the whole batch on any 429, a limit's wording or an answer no retry can change (arch_run.halt_reason); nothing is retried then. Never prints a key.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
OUT="$W/results/arch-main.jsonl"
mkdir -p "$W/logs"
BUDGET_H="${COUNT_BUDGET_H:-5}"
BUDGET_B="${COUNT_BUDGET_B:-25}"
BUDGET_BMAX="${COUNT_BUDGET_BMAX:-25}"
A3_TOOLS=32            # the deployment's tool count (the protocol check saw 32 in A3's requests); V3 checks every A3 turn against it

stamp() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }

guard() {
  grep -q "^ZAI_API_KEY=." "$W/keys.env" 2>/dev/null || { echo "no ZAI_API_KEY in $W/keys.env: run setup_keys.sh first"; return 1; }
  ARCH_CAPTURE="" bash "$HERE/arch_stack.sh" gateway || { echo "the gateway did not start"; return 1; }     # empty, not 0: the stack script captures requests when the variable is set to anything
  ( cd "$HARNESS" && python3 -B arch_freeze.py check --wsl ) || { echo "what is frozen differs from the manifest, or there is no manifest (criteria/freeze-manifest.json): no counted run starts"; return 1; }
  for f in config.yaml arch_callbacks.py arch_canon.py; do
    cmp -s "$HERE/gw/$f" "$W/gw/$f" || { echo "the gateway's copy of $f is not the repository's: no counted run starts"; return 1; }
  done
  cmp -s "$HERE/../results/prices-20261203.json" "$W/prices.json" || { echo "$W/prices.json is not the frozen price snapshot: no counted run starts"; return 1; }
  echo "guard: the freeze holds, the gateway's copies and the price list are the repository's"
}

run_block() {   # run_block STEP RUNNER_ARGS...
  local step="$1"; shift
  case " $* " in *" --resume "*) ;; *) if [ -s "$OUT" ] && grep -q "\"model_alias\": \"$MODEL\"" "$OUT" 2>/dev/null; then echo "$OUT already holds runs of $MODEL: use --resume (a second start would repeat them)"; return 1; fi ;; esac
  guard || return 1
  echo "count $step started UTC $(stamp)"
  ( cd "$HARNESS" && python3 -B arch_run.py run --tag main --a3-tools "$A3_TOOLS" "$@" ) 2>&1 | tee -a "$W/logs/count_$step.log"
  local st="${PIPESTATUS[0]}"
  echo "count $step exit status: $st ($( [ "$st" = 0 ] && echo finished || echo 'stopped: read the last lines, tell the owner, then --resume' ))"
  echo "count $step ended UTC $(stamp)"
  return "$st"
}

step="${1:-}"; [ $# -gt 0 ] && shift
case "$step" in
  guard) guard ;;
  h)     MODEL=h;    run_block h    --models h --budget-h "$BUDGET_H" "$@" ;;
  b)     MODEL=b;    run_block b    --models b --budget-b "$BUDGET_B" "$@" ;;
  bmax)  MODEL=bmax; run_block bmax --models bmax --archs A3 --budget-bmax "$BUDGET_BMAX" "$@" ;;
  summary)
    [ -s "$OUT" ] || { echo "no counted runs yet ($OUT)"; exit 1; }
    ( cd "$HARNESS" && python3 -B pilot_summary.py "$OUT" --prices "$W/prices.json" --gateway "$W/logs/gateway.jsonl" ) 2>&1 | cut -c1-400 ;;
  *) echo "usage: count.sh guard|h|b|bmax|summary  (h, b: [--resume])"; exit 2 ;;
esac
