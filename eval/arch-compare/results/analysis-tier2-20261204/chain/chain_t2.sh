#!/bin/bash
# chain_t2.sh: the tier-2 blocks in order, every line also in ~/tai-arch/logs/chain_t2.log.
# 2026-12-04 (the author's words, relayed by the design session): the time window and the usage pauses are cancelled. Started with COUNT2_ANYTIME=1 the chain waits for no clock time
# (count2.sh's time gate and Q gate are overridden by the same variable) and writes the ack for the usage pause after a hosted block itself, with the author's words as the note.
# Phase 1, the hosted blocks: a2h a2b long_h long_b a0h a1r_h, each through count2_block.sh. a1r_h is not started after $H_DEADLINE (it could not end before H's 48 hours end, 2026-12-05 03:53Z);
# without COUNT2_ANYTIME=1 it is skipped from UTC 12:00 on (the old window rule). The first hosted block that does not end with exit status 0 (halted, refused by a gate) ends phase 1; the reason is in the log
# and the later hosted steps are NOT run.
# Phase 2, the local model, not while a runner is running (without COUNT2_ANYTIME=1 also not before UTC 12:00): `qrun.sh up`, then a1r_q, then pc_q (each independent of the other), then `qrun.sh down`.
# CHAIN_HOSTED / CHAIN_LOCAL override the step lists (empty = none): one chain task can stay under the 12-hour task limit by running phase 1 and phase 2 as two tasks.
SP=<scratchpad>
S=<repo>/eval/arch-compare/stack
LOG="$HOME/tai-arch/logs/chain_t2.log"
RESULTS="${CHAIN_RESULTS:-$HOME/tai-arch/results}"
mkdir -p "$HOME/tai-arch/logs"
exec > >(tee -a "$LOG") 2>&1
ANYTIME="${COUNT2_ANYTIME:-0}"
NOT_BEFORE="2026-12-04T04:00:30Z"
Q_NOT_BEFORE="2026-12-04T12:00:30Z"
H_DEADLINE="2026-12-05T02:30:00Z"
ACK_NOTE="作者 12-04：'现在跑啊'；'……都不要等，开始。'"
HOSTED="${CHAIN_HOSTED-a2h a2b long_h long_b a0h a1r_h}"
LOCAL="${CHAIN_LOCAL-a1r_q pc_q}"
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
wait_until() { while [ "$(date -u +%s)" -lt "$(date -u -d "$1" +%s)" ]; do sleep 20; done; }
runner_running() { pgrep -f 'arch_run.py run|arch_tier2.py run' > /dev/null 2>&1; }
ack_block() {   # the numbers of the block are saved (count2.sh wrote its gate file): end the usage pause after it at once, with the author's words (count2.sh ack records what he said, not that he looked at the usage page)
  local step="$1"
  [ "$ANYTIME" = 1 ] || return 0
  case "$step" in
    a2h|a2b|long_h|long_b) bash "$S/count2.sh" ack "$step" "$ACK_NOTE" ;;
    a0h) printf 'UTC %s\n%s\n' "$(stamp)" "$ACK_NOTE" > "$RESULTS/usage-ok-t2-a0h"; echo "usage pause after a0h ended: $RESULTS/usage-ok-t2-a0h (count2.sh ack has no a0h case: the chain wrote the same file with the same note)" ;;
  esac
  echo "chain_t2: ack for $step at $(stamp)"
}
if runner_running; then echo "chain_t2: a runner is running: refusing to start"; exit 1; fi
echo "chain_t2: started $(stamp); COUNT2_ANYTIME=$ANYTIME; phase 1 (hosted: ${HOSTED:-none})"
if [ -n "$HOSTED" ]; then
  if [ "$ANYTIME" != 1 ]; then echo "chain_t2: phase 1 waits until $NOT_BEFORE"; wait_until "$NOT_BEFORE"; fi
  for step in $HOSTED; do
    if [ "$step" = a1r_h ]; then
      if [ "$ANYTIME" = 1 ]; then
        if [ "$(date -u +%s)" -ge "$(date -u -d "$H_DEADLINE" +%s)" ]; then echo "chain_t2: a1r_h skipped: it could not end before H's 48 hours end (2026-12-05 03:53Z), now $(stamp)"; continue; fi
      elif [ "$((10#$(date -u +%H)))" -ge 12 ]; then echo "chain_t2: a1r_h skipped: it cannot open before UTC 12:00 (now $(stamp))"; continue; fi
    fi
    extra=""
    # a0h: count2.sh's "already holds runs of the step" check matches the A0 x H long-session record that long_h wrote (its pattern is "arch": "A0", "model_alias": "h"), so it refuses a first start; --resume is the documented way past it, and the runner's resume keys on (model, arch, scenario, k), so none of the 60 a0h runs is skipped (12-04 04:10:54Z)
    [ "$step" = a0h ] && extra="--resume"
    echo "chain_t2: $step start $(stamp) ${extra}"
    bash "$SP/count2_block.sh" "$step" $extra
    rc=$?
    echo "chain_t2: $step exit $rc at $(stamp)"
    if [ "$rc" -ne 0 ]; then echo "chain_t2: phase 1 ends: $step did not end with 0 (halted, or refused by a gate; read the end of ~/tai-arch/logs/count2_$step.log); the later hosted steps are not run"; break; fi
    ack_block "$step"
  done
fi
[ -n "$LOCAL" ] || { echo "chain_t2: no local steps: done $(stamp)"; exit 0; }
if [ "$ANYTIME" != 1 ]; then echo "chain_t2: phase 2 (local model: $LOCAL) waits until $Q_NOT_BEFORE; now $(stamp)"; wait_until "$Q_NOT_BEFORE"; else echo "chain_t2: phase 2 (local model: $LOCAL) starts at $(stamp)"; fi
while runner_running; do echo "chain_t2: a runner is still running at $(stamp): waiting"; sleep 60; done
echo "chain_t2: qrun.sh up at $(stamp)"
bash "$S/qrun.sh" up
rc=$?
echo "chain_t2: qrun.sh up exit $rc at $(stamp)"
if [ "$rc" -ne 0 ]; then echo "chain_t2: the local model's server did not come up (AC power? memory?): the local steps are not run"; exit "$rc"; fi
for step in $LOCAL; do
  echo "chain_t2: $step start $(stamp)"
  bash "$SP/count2_block.sh" "$step"
  rc=$?
  echo "chain_t2: $step exit $rc at $(stamp)"
  [ "$rc" -eq 0 ] || echo "chain_t2: $step did not end with 0; the next local step is still tried"
done
echo "chain_t2: qrun.sh down: $(bash "$S/qrun.sh" down 2>&1 | tr '\n' ' ')"
echo "chain_t2: all steps done $(stamp)"
