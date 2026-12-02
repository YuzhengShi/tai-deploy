#!/usr/bin/env bash
# The REAL-model pilot of the architecture comparison (design 8.5): not counted, only finds problems and measures what the schedule and the budget need.
# Run in WSL after the owner has (1) typed the z.ai key with setup_keys.sh (and the account has a balance) and (2) approved P-short and the two notes (D5, approved 2026-12-03): from then
# on a real model may see them. Both hosted models are z.ai's (H: GLM-5.3-Flash, B: GLM-5.4); the owner has no Anthropic API.
#
#   pilot.sh probe      restart the gateway (it reads keys.env; ARCH_CAPTURE=1: every request is written to ~/tai-arch/logs/capture for the sameness check), then one tiny answer and one
#                       tool round trip through alias h and through alias b (arch_stack.sh probe): that the key and the balance work, that thinking enabled + reasoning_effort low are
#                       accepted, what the usage object holds (cached tokens, reasoning tokens). A few cents. Needs no approval of the personas.
#   pilot.sh h          the pilot on H: every architecture x s1, s4, m1, m2, s6, s9b once (24 runs), capped at $PILOT_CAP_H (default 2)
#   pilot.sh b          the pilot on B: A1 and A3 x the six scenarios once (12 runs), capped at $PILOT_CAP_B (default 5)
#   pilot.sh protocol   design 8.5 item 16, after both pilots: the newest A3 request (32 tools) and the newest A0/A1 request (no tools) of alias h and of alias b are compared, text against
#                       text (stack/protocol_check.py): the same system prompt and tool definitions
#   pilot.sh report     the per-run summary of the pilot records (arch-pilot.jsonl) with the price list: seconds, calls, tokens, tools, outcomes
#
# Never prints a key. Each step writes its log to ~/tai-arch/logs/pilot_<step>.log and exits at the first failure.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
W="${ARCH_HOME:-$HOME/tai-arch}"
HARNESS="$HERE/../harness"
CAP_H="${PILOT_CAP_H:-2}"
CAP_B="${PILOT_CAP_B:-5}"
mkdir -p "$W/logs"

need_key() { grep -q "^$1=." "$W/keys.env" 2>/dev/null || { echo "no $1 in $W/keys.env: run setup_keys.sh first"; exit 1; }; }

case "${1:-}" in
  probe)
    need_key ZAI_API_KEY
    ARCH_CAPTURE=1 bash "$HERE/arch_stack.sh" gateway || exit 1
    echo "== h (glm-5.3-flash): a tiny answer and a tool round trip through the gateway"
    bash "$HERE/arch_stack.sh" probe h
    echo "== b (glm-5.4): the same"
    bash "$HERE/arch_stack.sh" probe b ;;
  h)
    need_key ZAI_API_KEY
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilot --pilot --models h --budget-h "$CAP_H" ) 2>&1 | tee "$W/logs/pilot_h.log" ;;
  b)
    need_key ZAI_API_KEY
    ( cd "$HARNESS" && python3 -B arch_run.py run --tag pilot --pilot --models b --archs A1,A3 --budget-b "$CAP_B" ) 2>&1 | tee "$W/logs/pilot_b.log" ;;
  protocol)
    st=0
    for n in 32 0; do
      echo "== requests with $n tools ($([ "$n" = 32 ] && echo A3 || echo 'A0 / A1'))"
      ( cd "$HERE" && python3 -B protocol_check.py --h h --b b --ntools "$n" ) || st=1
    done
    exit $st ;;
  report)
    ( cd "$HARNESS" && python3 -B arch_analyze.py "$W/results/arch-pilot.jsonl" --tag pilot --prices "$W/prices.json" --out /tmp/pilot ) 2>&1 | cut -c1-400 ;;
  *) echo "usage: pilot.sh probe|h|b|protocol|report"; exit 2 ;;
esac
