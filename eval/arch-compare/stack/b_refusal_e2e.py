#!/usr/bin/env python3
"""End to end, in the dry run: what a REFUSAL of model B looks like through the whole stack (orchestrator, container, pi's Anthropic client, the gateway, the stand-in for Anthropic's API
that answers `stop_reason: "refusal"` to a message containing [[refuse]]), and what the runner makes of it (design 8.3, 9.4: a refusal is a result of the model, not an invalid run).

  python3 b_refusal_e2e.py [A1 A3 ...]      (default A1 A3; needs the stack up with the stand-in: arch_stack.sh anstub, gateway; run from eval/arch-compare/stack)

Prints, per architecture: what reached the student, the gateway's calls of the turn (how many, with finish_reason), validity() and count_stops(). Nothing is counted or kept
beyond the record file results/arch-b-refusal-e2e.jsonl in the stack's results folder.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "harness"))
import arch_run as ar  # noqa: E402

ARCHS = sys.argv[1:] or ["A1", "A3"]
SCN = {"id": "x_refuse", "kind": "turns", "persona": "ann", "turns": ["[[refuse]] hello there"], "checks": ar.ws.GENERIC}


def main():
    ar.preflight(["bdry"])
    out = ar.tai.RESULTS + "/arch-b-refusal-e2e.jsonl"
    for arch in ARCHS:
        ar.switch(arch, "bdry")
        t0, m0 = time.time(), time.monotonic()
        run = ar.run_turns(arch, "bdry", SCN, 1, 0)
        t1, m1 = time.time(), time.monotonic()
        why = ar.validity(run, arch, "bdry", SCN, t0, t1, round((t1 - t0) - (m1 - m0), 1), 0)
        turn = run["turns"][0]
        print("== %s" % arch)
        print("  reached the student: %r (timed out: %s, %.0f s)" % (turn["visible"][:160], turn["timed_out"], turn["seconds"]))
        print("  session/writer calls: %s" % [(c.get("role"), c.get("event"), c.get("finish_reason"), c.get("status")) for c in turn["gateway_calls"]])
        print("  arch_log.calls %d, failure %r" % (len((turn.get("arch_log") or {}).get("calls") or []), (turn.get("arch_log") or {}).get("failure")))
        print("  count_stops: %s | validity(): %s" % (ar.count_stops(run), why or "valid (a result of the model)"))
        ar.save_line(out, dict(run, arch=arch, model_alias="bdry", scenario="x_refuse", invalid=why, tag="refusal-e2e"))


if __name__ == "__main__":
    main()
