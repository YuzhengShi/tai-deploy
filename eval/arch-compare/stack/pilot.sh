#!/usr/bin/env bash
# The REAL-model pilot of the architecture comparison (design 8.5): not counted, only finds problems and measures what the schedule and the budget need.
# Run in WSL after the owner has (1) typed the z.ai key with setup_keys.sh (a key that can call the GLM Coding Plan endpoint) and (2) approved P-short and the two notes (D5, approved
# 2026-12-03): from then on a real model may see them. Both hosted models are z.ai's (H: GLM-5.3-Flash, B: GLM-5.4; the owner has no Anthropic API), reached at the Coding Plan endpoint
# (gw/config.yaml; the owner's decision of 2026-12-03). That plan's quota is SHARED with the live service: the runs go one at a time, and any 429 (or a limit's wording, or an answer no retry
# can change) stops the whole batch with the record saved (arch_run.halt_reason); resume with --resume after the answer has been looked at. The money numbers are list-price estimates.
# Order: `evidence` first (what the endpoint answers to the settings, and whether the key works there at all), then `probe`, `h`, `distinguish` (the gate: do the two model names answer
# differently? `b` refuses to run without a DIFFERENT verdict), `b`, `bmax`, `protocol`, `report`.
#   pilot.sh distinguish  stack/zai_distinguish.py: thinking disabled, temperature 0, three long-answer prompts and a repeat on each model, verbatim record in results/zai-distinguish-coding-<date>.md;
#                         exit status 0 different, 1 the same, 2 some the same, 3 incomplete
#
#   pilot.sh probe      restart the gateway (it reads keys.env; ARCH_CAPTURE=1: every request is written to ~/tai-arch/logs/capture for the sameness check), then one tiny answer and one
#                       tool round trip through alias h, b and bmax (arch_stack.sh probe): that the key works at the Coding Plan endpoint, that thinking enabled + clear_thinking false + the effort are
#                       accepted, what the usage object holds (cached tokens, reasoning tokens), and that the assistant message with its reasoning_content goes back with the tool result
#                       without an error (the replay). A few cents. Needs no approval of the personas.
#   pilot.sh h          the pilot on H: every architecture x s1, s4, m1, m2, s6, s9b once (24 runs), capped at $PILOT_CAP_H (default 2). A2 and A3 loop on tools: the check that the thinking
#                       sent back (the gateway keeps it) is accepted, no HTTP 400 in a multi-step loop (design 8.5 item 13)
#   pilot.sh b          the pilot on B (GLM-5.4, effort low): A1, A2 and A3 x the six scenarios once (18 runs), capped at $PILOT_CAP_B (default 5); A2 is here only for the same loop check
#   pilot.sh off        D15 (2026-12-03): the main cells h and b run with thinking DISABLED; A1 and A3 x s4, s6, s9b once on each (12 runs, results in arch-pilotoff.jsonl), capped at $PILOT_CAP_H and
#                       $PILOT_CAP_B: seconds, tokens and money in that setting (restarts the gateway first so that it reads the new config.yaml); not counted
#   pilot.sh bmax       design 8.5 item 15: A3 x s4, s6, s9b once on GLM-5.4 at effort max (3 runs, results in arch-pilotmax.jsonl), capped at $PILOT_CAP_BMAX (default 3); its low-effort counterpart
#                       is in the `b` pilot. Reports seconds, tokens and money, not the answers' quality
#   pilot.sh protocol   design 8.5 item 12, after both pilots: the newest A3 request (32 tools) and the newest A0/A1 request (no tools) of alias h and of alias b are compared, text against
#                       text (stack/protocol_check.py): the same system prompt and tool definitions
#   pilot.sh report     the pilot's numbers per run and per cell from the raw records (harness/pilot_summary.py: seconds, tokens with the thinking, cached, length stops, content filter, replay, money),
#                       and the analysis script's per-run summary of arch-pilot.jsonl with the price list (design 8.5 item 16: the money recomputed from the tokens measured)
#   pilot.sh evidence   a dated verbatim record of what the Coding Plan endpoint answers to the requests the settings depend on (stack/zai_observe.py -> results/zai-api-observations-coding-<date>.md;
#                       14 small requests, one at a time; nothing is overwritten; `evidence standard` would ask the pay-as-you-go endpoint instead)
#
# Never prints a key. Each step writes its log to ~/tai-arch/logs/pilot_<step>.log and exits at the first failure.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
CAP_H="${PILOT_CAP_H:-2}"
CAP_B="${PILOT_CAP_B:-5}"
CAP_BMAX="${PILOT_CAP_BMAX:-3}"
mkdir -p "$W/logs"

need_key() { grep -q "^$1=." "$W/keys.env" 2>/dev/null || { echo "no $1 in $W/keys.env: run setup_keys.sh first"; exit 1; }; }

case "${1:-}" in
  probe)
    need_key ZAI_API_KEY
    ARCH_CAPTURE=1 bash "$HERE/arch_stack.sh" gateway || exit 1
    echo "== h (glm-5.3-flash): a tiny answer and a tool round trip through the gateway"
    bash "$HERE/arch_stack.sh" probe h
    echo "== b (glm-5.4, effort low): the same"
    bash "$HERE/arch_stack.sh" probe b
    echo "== bmax (glm-5.4, effort max): the same"
    bash "$HERE/arch_stack.sh" probe bmax ;;
  h)
    need_key ZAI_API_KEY
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilot --pilot --models h --budget-h "$CAP_H" ) 2>&1 | tee "$W/logs/pilot_h.log" ;;
  distinguish)
    ( cd "$HERE" && python3 -B zai_distinguish.py ); st=$?
    echo "gate exit status $st (0 different: go on to b; 1 the same or 2 some the same: stop, tell the owner and the design session; 3 incomplete)"
    exit $st ;;
  b)
    need_key ZAI_API_KEY
    # the gate of the design session (2026-12-03): b only after `distinguish` has found the two names to answer differently (PILOT_SKIP_GATE=1 overrides, and the record then says nothing)
    if [ "${PILOT_SKIP_GATE:-0}" != 1 ]; then
      gate="$(ls -t "$HERE"/../results/zai-distinguish-coding-*.md 2>/dev/null | head -1)"
      if [ -z "$gate" ] || ! grep -q '^\*\*Verdict: DIFFERENT' "$gate"; then
        echo "no record of a DIFFERENT verdict from the two-model gate: run  pilot.sh distinguish  first (PILOT_SKIP_GATE=1 skips it)"; exit 1
      fi
    fi
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilot --pilot --models b --archs A1,A2,A3 --budget-b "$CAP_B" ) 2>&1 | tee "$W/logs/pilot_b.log" ;;
  bmax)
    need_key ZAI_API_KEY
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilotmax --pilot --models bmax --archs A3 --only s4_deadline_grade,s6_code_review,s9b_run_code_2turns --budget-bmax "$CAP_BMAX" ) 2>&1 | tee "$W/logs/pilot_bmax.log" ;;
  off)
    # D15 (2026-12-03): the main cells h and b run with thinking DISABLED; the small group that measures seconds, tokens and money in that setting (not counted, results in arch-pilotoff.jsonl)
    need_key ZAI_API_KEY
    ARCH_CAPTURE="" bash "$HERE/arch_stack.sh" gateway || exit 1       # the gateway reads the new config.yaml (no request capture)
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilotoff --pilot --models h,b --archs A1,A3 --only s4_deadline_grade,s6_code_review,s9b_run_code_2turns --budget-h "$CAP_H" --budget-b "$CAP_B" ) 2>&1 | tee "$W/logs/pilot_off.log" ;;
  evidence)
    if [ "${2:-}" = standard ]; then base="https://api.z.ai/api/paas/v4"; else base="https://api.z.ai/api/coding/paas/v4"; fi
    ( cd "$HERE" && python3 -B zai_observe.py --base "$base" ) ;;
  protocol)
    st=0
    for n in 32 0; do
      echo "== requests with $n tools ($([ "$n" = 32 ] && echo A3 || echo 'A0 / A1'))"
      ( cd "$HERE" && python3 -B protocol_check.py --h h --b b --ntools "$n" ) || st=1
    done
    exit $st ;;
  report)
    files=("$W/results/arch-pilot.jsonl"); for extra in arch-pilotmax arch-pilotoff; do [ -f "$W/results/$extra.jsonl" ] && files+=("$W/results/$extra.jsonl"); done
    ( cd "$HARNESS" && python3 -B pilot_summary.py "${files[@]}" --prices "$W/prices.json" --gateway "$W/logs/gateway.jsonl" ) 2>&1 | cut -c1-400
    echo; echo "== the analysis script's summary of arch-pilot.jsonl"
    ( cd "$HARNESS" && python3 -B arch_analyze.py "$W/results/arch-pilot.jsonl" --tag pilot --prices "$W/prices.json" --out /tmp/pilot ) 2>&1 | cut -c1-400 ;;
  *) echo "usage: pilot.sh probe|h|distinguish|b|bmax|off|protocol|report|evidence"; exit 2 ;;
esac
