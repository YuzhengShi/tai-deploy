#!/usr/bin/env bash
# The COUNTED runs of the architecture comparison on the hosted models (design 8 and 11, criteria section 4). Run in WSL, only after the freeze (design 8.4): every step first checks that what is
# frozen is as it was frozen and that the gateway's copies are the repository's, and refuses to start otherwise.
#
#   count.sh guard                 restart the gateway (so that its copies of config.yaml, arch_callbacks.py and arch_canon.py are the repository's, without request capture), then check the freeze
#                                  (harness/arch_freeze.py check --wsl), the gateway's copies and the price list; exit 0 only when all hold
#   count.sh h [--resume]          tier 1 on H: A0 x s4 (10), A1 (70), A3 (70) = 150 runs, one at a time, list-price estimate capped at $COUNT_BUDGET_H (default 5)
#   count.sh b [--resume]          tier 1 on B: A1 (70), A3 (70) = 140 runs, capped at $COUNT_BUDGET_B (default 25); waits for the usage gate after H (below)
#   count.sh bmax [ARGS...]        the cell 2b, the best version (A3 x B at thinking enabled, effort max, the full 70, tier 1 after the 2x2; D15, 2026-12-03): ARGS go to the runner (for example
#                                  --only s4_deadline_grade,s6_code_review,s9b_run_code_2turns --n 10 for a smaller run), capped at $COUNT_BUDGET_BMAX (default 25); waits for the usage gate after B
#   count.sh q [--resume]          tier 1 on Q (the local model): A1 (70), A3 (70), A2 (70) = 210 runs, one at a time, no usage gate (it costs no quota); `qrun.sh up` first; never while a hosted block runs
#   count.sh ack h|b "NOTE"        open the usage gate after that block at once (before the 15 minutes are over): run it ONLY when the owner has said go; NOTE says what the owner said
#   count.sh summary               seconds, tokens, money and validity of every attempt so far, per run and per cell (harness/pilot_summary.py: it prints no outcome)
#
# THE USAGE GATE (design session, 2026-12-03): a counted block sends several times the pilot's calls and may fall into one quota window of the plan, which the live service shares; the stop rule only
# acts when the quota is already used up, and then the live service has stopped too. So after the H block FINISHES the batch stops: harness/count_report.py prints how many model calls the segment sent
# (the same numbers are saved in results/gate-after-h.txt), they go to the owner and the design session (the owner may look at the plan's usage page in the z.ai console), and count.sh b starts after a
# pause of 15 minutes from then ($COUNT_GATE_SECONDS, default 900), or at once after count.sh ack h. The owner is not waited for. The same after B, before 2b. A block that halts on a quota answer
# sets no gate; after its --resume has finished, the gate is set (and an earlier ack is cleared).
#
# Results: ~/tai-arch/results/arch-main.jsonl (tag main). A refused or halted batch is resumed with --resume once the answer that stopped it has been looked at (the halted attempt is not a try).
# Money is a LIST-PRICE ESTIMATE (the Coding Plan is not billed per token). Each step prints its start and end in UTC: that is what the owner reads the live gateway's log against.
# The runner stops the whole batch on any 429, a limit's wording or an answer no retry can change (arch_run.halt_reason); nothing is retried then. Never prints a key.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
RESULTS="$W/results"
OUT="$RESULTS/arch-main.jsonl"
mkdir -p "$W/logs"
BUDGET_H="${COUNT_BUDGET_H:-5}"
BUDGET_B="${COUNT_BUDGET_B:-25}"
BUDGET_BMAX="${COUNT_BUDGET_BMAX:-25}"
A3_TOOLS=32            # the deployment's tool count (the protocol check saw 32 in A3's requests); V3 checks every A3 turn against it

stamp() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
gate_file() { echo "$RESULTS/gate-after-$1.txt"; }
ok_file() { echo "$RESULTS/usage-ok-$1"; }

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

need_gate() {   # need_gate PREVIOUS: the previous block finished, its numbers were reported, and 15 minutes have passed since (or the owner has said go sooner)
  local prev="$1" gate wait_s
  gate="$(gate_file "$prev")"
  [ -s "$gate" ] || { echo "the $prev block has not finished ($gate is missing): run  count.sh $prev  first"; return 1; }
  local passed="$RESULTS/usage-gate-passed-$prev.txt"
  if [ -s "$(ok_file "$prev")" ]; then
    printf 'UTC %s\nthe usage gate after the %s block was opened early by an ack: %s\n' "$(stamp)" "$prev" "$(tail -n 1 "$(ok_file "$prev")")" > "$passed"
    return 0
  fi
  wait_s=$(( ${COUNT_GATE_SECONDS:-900} - ( $(date +%s) - $(stat -c %Y "$gate") ) ))
  if [ "$wait_s" -gt 0 ]; then
    echo "USAGE GATE: the $prev block finished at $(date -u -d "@$(stat -c %Y "$gate")" +%H:%M:%SZ) and its numbers are in $gate; the owner has been told and may look at the plan's usage page."
    echo "The next block starts after the pause of $(( ${COUNT_GATE_SECONDS:-900} / 60 )) minutes, or at once after  count.sh ack $prev \"<what the owner said>\"  (waiting $wait_s s)."
    while [ "$wait_s" -gt 0 ] && [ ! -s "$(ok_file "$prev")" ]; do sleep 10; wait_s=$((wait_s - 10)); done
  fi
  if [ -s "$(ok_file "$prev")" ]; then
    printf 'UTC %s\nthe usage gate after the %s block was opened early by an ack: %s\n' "$(stamp)" "$prev" "$(tail -n 1 "$(ok_file "$prev")")" > "$passed"
  else
    printf 'UTC %s\nthe pause of %s minutes after the %s block ended without an answer from the owner (no ack). The owner has NOT confirmed that he looked at the plan'"'"'s usage page: his words of 2026-12-03, relayed by the design session, hand the decisions over; they are not that confirmation.\n' "$(stamp)" "$(( ${COUNT_GATE_SECONDS:-900} / 60 ))" "$prev" > "$passed"
  fi
  return 0
}

finish_block() {   # finish_block MODEL: the block finished: save and print its numbers, close the gate (an earlier ack no longer holds), and STOP
  local m="$1"
  rm -f "$(ok_file "$m")"
  ( cd "$HARNESS" && python3 -B count_report.py "$m" --results "$OUT" --gateway "$W/logs/gateway.jsonl" --write "$(gate_file "$m")" ) || return 1
  printf '\nNOTE (2026-12-03): the owner has NOT confirmed that he looked at the plan'"'"'s usage page. His words, relayed by the design session (the lecturer'"'"'s name left out): "不要问我这么多问题。你按最能反映导师邮件意思的思路来进行实验" and "你不要废话这么多了。先开始，有问题你自己解决": he hands the decisions over. The next block starts after the pause without waiting for him; if he says stop, it stops.\n' >> "$(gate_file "$m")"
  echo
  echo "USAGE GATE: the $m block is finished and the batch stops here. Report the numbers above to the owner and the design session now (the owner may look at the plan's usage page in the z.ai console)."
  echo "The next block starts after a pause of $(( ${COUNT_GATE_SECONDS:-900} / 60 )) minutes from the time of $(gate_file "$m"), or at once after  count.sh ack $m \"<what the owner said>\"."
}

run_block() {   # run_block STEP RUNNER_ARGS...
  local step="$1"; shift
  case " $* " in *" --resume "*) ;; *) if [ -s "$OUT" ] && grep -q "\"model_alias\": \"$MODEL\"" "$OUT" 2>/dev/null; then echo "$OUT already holds runs of $MODEL: use --resume (a second start would repeat them)"; return 1; fi ;; esac
  pgrep -f "arch_run.py run" >/dev/null 2>&1 && { echo "another batch of the runner is running: Q and a hosted block never run together, and two blocks of one model never at once"; return 1; }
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
  h)     MODEL=h;    run_block h    --models h --budget-h "$BUDGET_H" "$@" && finish_block h ;;
  b)     MODEL=b;    need_gate h || exit 1; run_block b    --models b --budget-b "$BUDGET_B" "$@" && finish_block b ;;
  bmax)  MODEL=bmax; need_gate b || exit 1; run_block bmax --models bmax --archs A3 --budget-bmax "$BUDGET_BMAX" "$@" && finish_block bmax ;;
  q)     MODEL=q;    run_block q --models q "$@" ;;      # the local model costs no quota, so no usage gate; qrun.sh up first (the charger connected, the memory enough); the runner waits for the charger between runs
  ack)
    blk="${1:-}"; note="${2:-}"
    case "$blk" in h|b) ;; *) echo "usage: count.sh ack h|b \"what the owner said after looking at the usage page\""; exit 2 ;; esac
    [ -n "$note" ] || { echo "no note: say what the owner said (who looked at the usage page, when, and that they said go)"; exit 2; }
    [ -s "$(gate_file "$blk")" ] || { echo "the $blk block has not finished: there is nothing to acknowledge"; exit 1; }
    printf 'UTC %s\n%s\n' "$(stamp)" "$note" > "$(ok_file "$blk")"
    echo "usage gate after $blk opened: $(ok_file "$blk")" ;;
  summary)
    [ -s "$OUT" ] || { echo "no counted runs yet ($OUT)"; exit 1; }
    ( cd "$HARNESS" && python3 -B pilot_summary.py "$OUT" --prices "$W/prices.json" --gateway "$W/logs/gateway.jsonl" ) 2>&1 | cut -c1-400 ;;
  *) echo "usage: count.sh guard|h|b|bmax|ack|summary  (h, b: [--resume])"; exit 2 ;;
esac
