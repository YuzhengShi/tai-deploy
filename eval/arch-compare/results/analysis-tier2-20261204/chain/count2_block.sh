#!/bin/bash
# count2_block.sh STEP [ARGS]: stop the local model's server first (Q and a hosted block never run together), then one count2.sh step (a2h, a2b, long_h, long_b, a0h, a1r_h, a1r_q, pc_q, ack, summary, guard)
step="$1"; shift
S=<repo>/eval/arch-compare/stack
case "$step" in
  a2h|a2b|long_h|long_b|a0h|a1r_h)
    echo "stopping the local model's server before the hosted block: $(bash "$S/qrun.sh" down 2>&1 | tr '\n' ' ')" ;;
esac
date -u +"count2 $step (wrapper) started UTC %Y-%m-%dT%H:%M:%SZ"
bash "$S/count2.sh" "$step" "$@"
rc=$?
echo "count2 $step (wrapper) exit status: $rc"
date -u +"count2 $step (wrapper) ended UTC %Y-%m-%dT%H:%M:%SZ"
exit $rc
