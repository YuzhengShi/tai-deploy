#!/bin/bash
# the rest of tier 2 after the a0h refusal of 2026-12-04 04:10:54Z: a0h (with --resume, see chain_t2.sh) and a1r_h, then the local steps a1r_q and pc_q (default CHAIN_LOCAL)
export COUNT2_ANYTIME=1
export CHAIN_HOSTED="a0h a1r_h"
exec bash <scratchpad>/chain_t2.sh
