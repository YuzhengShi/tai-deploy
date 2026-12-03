#!/usr/bin/env bash
# The TIER-2 hosted blocks of the architecture comparison (criteria section 11, revision of 2026-12-03; design 8.1, tier 2). Run in WSL, only after the freeze and after the tier-1 blocks. It uses the FROZEN
# runner through harness/arch_tier2.py (nothing frozen is edited), writes to ~/tai-arch/results-t2/arch-main.jsonl (tag main, every run record stamped "tier": 2: the analysis reads it as --tag main
# --tier 2; never into the counted tier-1 file results/arch-main.jsonl) and starts every step with count.sh's own guard (the freeze, the gateway's copies, the price list).
#
#   count2.sh guard                  count.sh guard (restarts the gateway: never while a batch runs)
#   count2.sh a2h [--resume]         item 1: A2 x H, the 11 scenarios, 70 runs; needs the tier-1 hosted blocks finished (results/gate-after-bmax.txt)
#   count2.sh a2b [--resume]         item 1: A2 x B, 70 runs; after the usage pause that follows a2h
#   count2.sh long_h [--resume]      item 3: the long session (30 messages and one pause), one run of each architecture A0, A1, A2, A3 on H: 4 runs; after a2b
#   count2.sh long_b [--resume]      item 3: the same on B; after long_h
#   count2.sh a0h [--resume]         item 4: A0 x H on the ten scenarios other than s4 (60 runs; s4's 10 are tier 1); after long_b
#   count2.sh a1r_h [--resume]       item 5: A1r x H (A1 plus a router written as code, harness/arch_variants.py), s6 and s9b, 20 runs; after a0h
#   count2.sh a1r_q [--resume]       item 5: A1r x Q, 20 runs (the local model: no quota, no usage pause, no time window; not before $COUNT2_Q_NOT_BEFORE, default 2026-12-04T12:00:00Z); `qrun.sh up` first
#   count2.sh pc_q [--resume]        item 6: the persona contrast on Q (A2's five tools with the full persona, A3's tools with the short one), s4, 10 runs each; same conditions as a1r_q
#   count2.sh ack STEP "NOTE"        end the usage pause after STEP (a2h, a2b, long_h or long_b) at once: run it ONLY when the owner has said go; NOTE says what the owner said
#   count2.sh summary                seconds, tokens, money and validity of every attempt so far (harness/pilot_summary.py: it prints no outcome)
#
# Each block costs at most what the cap allows: list-price estimate of the whole tier-2 file on that model, $COUNT2_BUDGET_H (default 3) for H and $COUNT2_BUDGET_B (default 10) for B. The step that must
# have finished before this one is the one above; COUNT2_PREV=STEP names another (a step that was left out; say why in the criteria's section 11). The patrol cells (item 2) have no step here.
#
# THE REVISION GATE: the criteria do not freeze tier 2 ("to run it, add a revision first", section 11). A block starts only when the criteria's section 11 names the entry's four files as they are now,
# by sha256: harness/arch_tier2.py, harness/arch_variants.py, harness/reconcile_calls.py, stack/count2.sh and stack/route_tools.mjs (the entry lists them; a later change to any of them needs a new entry).
#
# THE TIME GATE (design session, 2026-12-03): the plan's quota is shared with the live service, whose students use it in the US Eastern day. So a hosted tier-2 block is not opened before
# $COUNT2_NOT_BEFORE (default 2026-12-04T04:00:00Z, 23:00 US Eastern) and, from then on, only when the hour in UTC is in [$COUNT2_WINDOW_FROM, $COUNT2_WINDOW_TO) (default 4 to 12). A block that has begun runs
# to its end; the gate is checked when a step is asked for and again just before the runner starts (after the usage pause). COUNT2_ANYTIME=1 overrides it (say why in the criteria's section 11).
#
# The usage pause is count.sh's: after a block the batch stops, the numbers (harness/count_report.py) are saved in results/gate-t2-after-STEP.txt and go to the owner and the design session, and the next block
# starts after $COUNT_GATE_SECONDS (default 900) or at once after an ack. The runner's stop rules (any 429, a limit's wording, a status no retry can change) are the runner's own. A tier-2 batch is started
# with the label `arch_run.py run (tier 2 ...)` in its command line, so that count.sh and qrun.sh, which look for a running batch with `pgrep -f "arch_run.py run"`, see it. Never prints a key.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
RESULTS="$W/results"                      # the gate files live here, next to count.sh's
OUT="$W/results-t2/arch-main.jsonl"       # the tier-2 records (arch_tier2.py makes the directory)
mkdir -p "$W/logs"
BUDGET_H="${COUNT2_BUDGET_H:-3}"
BUDGET_B="${COUNT2_BUDGET_B:-10}"
A3_TOOLS=32            # the deployment's tool count (count.sh's value); V3 checks every A3 turn against it
LABEL="arch_run.py run (tier 2, through arch_tier2.py)"

CRITERIA="${COUNT2_CRITERIA:-$HERE/../criteria/arch-compare-criteria.md}"      # (the override is for the tests of this script)

stamp() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
gate_file() { echo "$RESULTS/gate-t2-after-$1.txt"; }
ok_file() { echo "$RESULTS/usage-ok-t2-$1"; }

revision_gate() {   # the criteria do not freeze tier 2 ("to run it, add a revision first"): section 11 must name the tier-2 entry's files as they are now, by sha256
  local f sha missing=""
  for f in harness/arch_tier2.py harness/arch_variants.py harness/reconcile_calls.py stack/count2.sh stack/route_tools.mjs; do
    sha="$(sha256sum "$HERE/../$f" | cut -c1-64)"
    grep -q "$sha" "$CRITERIA" 2>/dev/null || missing="$missing $f"
  done
  if [ -n "$missing" ]; then echo "REVISION GATE: the criteria's section 11 does not name these files as they are now (sha256):$missing. Add the revision first, then start the block."; return 1; fi
  return 0
}

time_gate() {   # no new hosted tier-2 block before COUNT2_NOT_BEFORE, and then only inside the UTC hours [COUNT2_WINDOW_FROM, COUNT2_WINDOW_TO)
  local not_before="${COUNT2_NOT_BEFORE:-2026-12-04T04:00:00Z}" from="${COUNT2_WINDOW_FROM:-4}" to="${COUNT2_WINDOW_TO:-12}" now_s nb_s hour
  if [ "${COUNT2_ANYTIME:-0}" = 1 ]; then echo "time gate overridden (COUNT2_ANYTIME=1) at UTC $(stamp)"; return 0; fi
  now_s=$(date -u +%s); nb_s=$(date -u -d "$not_before" +%s 2>/dev/null) || { echo "TIME GATE: COUNT2_NOT_BEFORE=$not_before is not a date"; return 1; }
  if [ "$now_s" -lt "$nb_s" ]; then echo "TIME GATE: no tier-2 hosted block starts before $not_before (now $(stamp)); COUNT2_ANYTIME=1 overrides"; return 1; fi
  hour=$((10#$(date -u +%H)))
  if [ "$hour" -lt "$from" ] || [ "$hour" -ge "$to" ]; then echo "TIME GATE: a new tier-2 hosted block opens only between UTC $from:00 and $to:00 (now $(stamp)); COUNT2_ANYTIME=1 overrides"; return 1; fi
  return 0
}

need_gate() {   # need_gate WHAT GATE_FILE OK_FILE PASSED_FILE: the previous block finished, its numbers were saved, and the pause has passed (or an ack ended it)
  local what="$1" gate="$2" okf="$3" passed="$4" wait_s
  [ -s "$gate" ] || { echo "$what has not finished ($gate is missing)"; return 1; }
  if [ -s "$okf" ]; then
    printf 'UTC %s\nthe usage pause after %s was ended early by an ack: %s\n' "$(stamp)" "$what" "$(tail -n 1 "$okf")" > "$passed"
    return 0
  fi
  wait_s=$(( ${COUNT_GATE_SECONDS:-900} - ( $(date +%s) - $(stat -c %Y "$gate") ) ))
  if [ "$wait_s" -gt 0 ]; then
    echo "USAGE PAUSE: $what finished at $(date -u -d "@$(stat -c %Y "$gate")" +%H:%M:%SZ) and its numbers are in $gate; the owner has been told and may look at the plan's usage page."
    echo "The next block starts after the pause of $(( ${COUNT_GATE_SECONDS:-900} / 60 )) minutes, or at once after  count2.sh ack STEP \"<what the owner said>\"  (waiting $wait_s s)."
    while [ "$wait_s" -gt 0 ] && [ ! -s "$okf" ]; do sleep 10; wait_s=$((wait_s - 10)); done
  fi
  if [ -s "$okf" ]; then
    printf 'UTC %s\nthe usage pause after %s was ended early by an ack: %s\n' "$(stamp)" "$what" "$(tail -n 1 "$okf")" > "$passed"
  else
    printf 'UTC %s\nthe pause of %s minutes after %s ended without an answer from the owner (no ack). The owner has NOT confirmed that he looked at the plan'"'"'s usage page.\n' "$(stamp)" "$(( ${COUNT_GATE_SECONDS:-900} / 60 ))" "$what" > "$passed"
  fi
  return 0
}

reconcile_note() {   # reconcile_note STEP MODEL: the records against the gateway log (harness/reconcile_calls.py reads only): the lines that matter are printed, the whole list is saved beside the gate file
  local s="$1" m="$2"
  ( cd "$HARNESS" && python3 -B reconcile_calls.py "$OUT" --model "$m" --gateway "$W/logs/gateway.jsonl" --prices "$W/prices.json" --out "$RESULTS/reconcile-t2-after-$s.txt" | grep -E "^model |DUPLICATE|MISSED|CROSS-RUN|CROSS-TURN|NOT IN LOG|RESENT|OVERLAP|STUDENT WAIT|NET of|^    (h|b|bmax|q) +A" ) || echo "(the reconciliation did not run)"
  echo "the whole reconciliation: $RESULTS/reconcile-t2-after-$s.txt"
}

finish_block() {   # finish_block STEP MODEL: the block finished: save and print its numbers, end any earlier ack, and STOP (the usage pause follows)
  local s="$1" m="$2"
  rm -f "$(ok_file "$s")"
  ( cd "$HARNESS" && python3 -B count_report.py "$m" --results "$OUT" --gateway "$W/logs/gateway.jsonl" --write "$(gate_file "$s")" ) || return 1
  printf '\nNOTE: tier 2 (criteria section 11). The owner has NOT confirmed that he looked at the plan'"'"'s usage page; the next block starts after the pause without waiting for him, and if he says stop, it stops.\n' >> "$(gate_file "$s")"
  reconcile_note "$s" "$m"
  echo
  echo "USAGE PAUSE: the $s block is finished and the batch stops here. Report the numbers above to the owner and the design session now."
  echo "The next block starts after a pause of $(( ${COUNT_GATE_SECONDS:-900} / 60 )) minutes from the time of $(gate_file "$s"), or at once after  count2.sh ack $s \"<what the owner said>\"."
}

run_block() {   # run_block STEP HOLDS_PATTERN RUNNER_ARGS...: HOLDS_PATTERN (grep -E) finds the step's runs already in the results file
  local step="$1" holds="$2"; shift 2
  case " $* " in *" --resume "*) ;; *) if [ -s "$OUT" ] && grep -Eq "$holds" "$OUT" 2>/dev/null; then echo "$OUT already holds runs of the step $step: use --resume (a second start would repeat them)"; return 1; fi ;; esac
  pgrep -f "arch_run.py run" >/dev/null 2>&1 && { echo "a batch of the runner is running: Q and a hosted block never run together, and two hosted blocks never at once"; return 1; }
  time_gate || return 1                    # again, right before the start: the usage pause may have carried the clock past the window
  bash "$HERE/count.sh" guard || return 1
  echo "count2 $step started UTC $(stamp)"
  ( cd "$HARNESS" && python3 -B arch_tier2.py run --step "$step" --process-label "$LABEL" --a3-tools "$A3_TOOLS" "$@" ) 2>&1 | tee -a "$W/logs/count2_$step.log"
  local st="${PIPESTATUS[0]}"
  echo "count2 $step exit status: $st ($( [ "$st" = 0 ] && echo finished || echo 'stopped: read the last lines, tell the owner, then --resume' ))"
  echo "count2 $step ended UTC $(stamp)"
  return "$st"
}

prev_of() {   # the step whose usage pause must have passed before STEP (COUNT2_PREV names another one)
  if [ -n "${COUNT2_PREV:-}" ]; then echo "$COUNT2_PREV"; return; fi
  case "$1" in a2b) echo a2h ;; long_h) echo a2b ;; long_b) echo long_h ;; a0h) echo long_b ;; a1r_h) echo a0h ;; esac
}

q_gate() {   # the local model costs no quota: no usage pause and no window of hours, only "not before COUNT2_Q_NOT_BEFORE" (the hosted tier-2 blocks go first, in the US Eastern night)
  local not_before="${COUNT2_Q_NOT_BEFORE:-2026-12-04T12:00:00Z}" now_s nb_s
  if [ "${COUNT2_ANYTIME:-0}" = 1 ]; then echo "Q gate overridden (COUNT2_ANYTIME=1) at UTC $(stamp)"; return 0; fi
  now_s=$(date -u +%s); nb_s=$(date -u -d "$not_before" +%s 2>/dev/null) || { echo "Q GATE: COUNT2_Q_NOT_BEFORE=$not_before is not a date"; return 1; }
  if [ "$now_s" -lt "$nb_s" ]; then echo "Q GATE: no tier-2 block on the local model starts before $not_before (now $(stamp)); COUNT2_ANYTIME=1 overrides"; return 1; fi
  return 0
}

run_q_block() {   # run_q_block STEP HOLDS_PATTERN RUNNER_ARGS...: like run_block without the time gate and the guard of the hosted gateway keys (the local model's server must be up: the runner's preflight says)
  local step="$1" holds="$2"; shift 2
  case " $* " in *" --resume "*) ;; *) if [ -s "$OUT" ] && grep -Eq "$holds" "$OUT" 2>/dev/null; then echo "$OUT already holds runs of the step $step: use --resume (a second start would repeat them)"; return 1; fi ;; esac
  pgrep -f "arch_run.py run" >/dev/null 2>&1 && { echo "a batch of the runner is running: Q and a hosted block never run together"; return 1; }
  bash "$HERE/count.sh" guard || return 1
  echo "count2 $step started UTC $(stamp)"
  ( cd "$HARNESS" && python3 -B arch_tier2.py run --step "$step" --process-label "$LABEL" --a3-tools "$A3_TOOLS" "$@" ) 2>&1 | tee -a "$W/logs/count2_$step.log"
  local st="${PIPESTATUS[0]}"
  echo "count2 $step exit status: $st ($( [ "$st" = 0 ] && echo finished || echo 'stopped: read the last lines, tell the owner, then --resume' ))"
  echo "count2 $step ended UTC $(stamp)"
  [ "$st" = 0 ] && ( cd "$HARNESS" && python3 -B count_report.py q --results "$OUT" --gateway "$W/logs/gateway.jsonl" 2>&1 | head -n 12 )
  [ "$st" = 0 ] && reconcile_note "$step" q
  return "$st"
}

step="${1:-}"; [ $# -gt 0 ] && shift
case "$step" in
  guard) bash "$HERE/count.sh" guard ;;
  a2h)
    revision_gate || exit 1
    time_gate || exit 1
    need_gate "the 2b block (the last of tier 1 on the hosted models)" "$RESULTS/gate-after-bmax.txt" "$(ok_file bmax)" "$RESULTS/usage-gate-passed-t2-a2h.txt" || exit 1
    run_block a2h '"arch": "A2", "model_alias": "h"' --budget-h "$BUDGET_H" "$@" && finish_block a2h h ;;
  a1r_q|pc_q)
    case "$step" in
      a1r_q) HOLDS='"arch": "A1r", "model_alias": "q"' ;;
      pc_q)  HOLDS='"arch": "A(2F|3S)", "model_alias": "q"' ;;
    esac
    revision_gate || exit 1
    q_gate || exit 1
    run_q_block "$step" "$HOLDS" "$@" ;;
  a2b|long_h|long_b|a0h|a1r_h)
    case "$step" in
      a2b)    MODEL=b; BFLAG=--budget-b; BUD="$BUDGET_B"; HOLDS='"arch": "A2", "model_alias": "b"' ;;
      long_h) MODEL=h; BFLAG=--budget-h; BUD="$BUDGET_H"; HOLDS='"model_alias": "h".*"scenario": "long_session"' ;;
      long_b) MODEL=b; BFLAG=--budget-b; BUD="$BUDGET_B"; HOLDS='"model_alias": "b".*"scenario": "long_session"' ;;
      a0h)    MODEL=h; BFLAG=--budget-h; BUD="$BUDGET_H"; HOLDS='"arch": "A0", "model_alias": "h"' ;;
      a1r_h)  MODEL=h; BFLAG=--budget-h; BUD="$BUDGET_H"; HOLDS='"arch": "A1r", "model_alias": "h"' ;;
    esac
    prev="$(prev_of "$step")"
    revision_gate || exit 1
    time_gate || exit 1
    need_gate "the $prev block" "$(gate_file "$prev")" "$(ok_file "$prev")" "$RESULTS/usage-gate-passed-t2-$step.txt" || exit 1
    run_block "$step" "$HOLDS" "$BFLAG" "$BUD" "$@" && finish_block "$step" "$MODEL" ;;
  ack)
    blk="${1:-}"; note="${2:-}"
    case "$blk" in a2h|a2b|long_h|long_b) ;; *) echo "usage: count2.sh ack a2h|a2b|long_h|long_b \"what the owner said\""; exit 2 ;; esac
    [ -n "$note" ] || { echo "no note: say what the owner said (who looked at the usage page, when, and that they said go)"; exit 2; }
    [ -s "$(gate_file "$blk")" ] || { echo "the $blk block has not finished: there is nothing to acknowledge"; exit 1; }
    printf 'UTC %s\n%s\n' "$(stamp)" "$note" > "$(ok_file "$blk")"
    echo "usage pause after $blk ended: $(ok_file "$blk")" ;;
  summary)
    [ -s "$OUT" ] || { echo "no tier-2 runs yet ($OUT)"; exit 1; }
    ( cd "$HARNESS" && python3 -B pilot_summary.py "$OUT" --prices "$W/prices.json" --gateway "$W/logs/gateway.jsonl" ) 2>&1 | cut -c1-400 ;;
  *) echo "usage: count2.sh guard|a2h|a2b|long_h|long_b|a0h|a1r_h|a1r_q|pc_q|ack|summary  (the steps: [--resume])"; exit 2 ;;
esac
