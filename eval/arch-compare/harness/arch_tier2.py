"""The tier-2 cells of the architecture comparison, run with the FROZEN runner (arch_run.py is not edited): criteria section 11, revision of 2026-12-03.

  python3 arch_tier2.py plan --step a2h|a2b|a0h [runner args]
  python3 arch_tier2.py run  --step a2h|a2b|a0h [runner args, for example --resume --budget-h 3]

The three steps (design 8.1, tier 2, items 1 and 4):
  a2h  A2 x H, the 11 scenarios, 70 runs       (the thin loop on the cheap model)
  a2b  A2 x B, the 11 scenarios, 70 runs       (the thin loop on the top model)
  a0h  A0 x H, the ten scenarios other than s4, 60 runs   (s4's 10 runs of A0 are tier 1, in the main file)

What this file does, and nothing else: for the length of ONE process it gives three names of arch_run other values -- `cells` (which cell exists), `A0_ONLY` (the step a0h only: every scenario but s4)
and `save_line` (every run record is written with "tier": 2, the runner writes 1) -- and calls arch_run.main() with --models, --archs and --tag t2, so the results go to arch-t2.jsonl and never into the
counted tier-1 file (arch-main.jsonl). The plan, the checks (V3: the cell's thinking setting, A2's five tools and persona, no tools in A0), the stop rules, the cost estimate and the records are the runner's own.
Importing this file changes nothing in arch_run; only apply() does, and restore() undoes it (the tests use both). Descriptive analysis: arch_analyze.py RESULTS --tag t2 --tier 2 (no rule is applied).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arch_run as R   # noqa: E402  (needs the prepared stack, like the runner itself)

TAG = "t2"
TIER = 2
STEPS = {
    "a2h": {"model": "h", "arch": "A2", "a0_rest": False},
    "a2b": {"model": "b", "arch": "A2", "a0_rest": False},
    "a0h": {"model": "h", "arch": "A0", "a0_rest": True},
}
FORBIDDEN = ("--models", "--archs", "--tag", "--pilot")      # the step fixes them; a second value would send the results somewhere else or run other cells


def apply(step):
    """Give arch_run the tier-2 values for this step. Returns the saved originals for restore()."""
    spec = STEPS[step]
    saved = {"cells": R.cells, "save_line": R.save_line, "A0_ONLY": R.A0_ONLY}
    wanted = {spec["model"]: (spec["arch"],)}
    original_save_line = R.save_line

    def cells(tier=1, models=R.MODELS, archs=R.ARCHS):
        return [(m, a) for m in models for a in wanted.get(m, ()) if a in archs]

    def save_line(path, obj):
        if isinstance(obj, dict) and obj.get("kind") != "env" and "run_id" in obj:      # a run record (the environment record of a block has no tier)
            obj = dict(obj, tier=TIER)
        original_save_line(path, obj)

    R.cells = cells
    R.save_line = save_line
    if spec["a0_rest"]:
        R.A0_ONLY = set(R.ORDER) - {"s4_deadline_grade"}
    return saved


def restore(saved):
    R.cells, R.save_line, R.A0_ONLY = saved["cells"], saved["save_line"], saved["A0_ONLY"]


def runner_args(step, cmd, rest):
    """The argument list arch_run.main() gets: the step's cell and tag, then the caller's own (budget, --resume ...)."""
    spec = STEPS[step]
    bad = [a for a in rest if a in FORBIDDEN]
    if bad:
        raise SystemExit("%s: the step %s fixes these itself, do not pass them" % (", ".join(bad), step))
    return [cmd, "--models", spec["model"], "--archs", spec["arch"], "--tag", TAG] + list(rest)


def strip_label(argv):
    """`--process-label TEXT` is ignored: it only puts TEXT into this process's command line. count.sh and qrun.sh find a running batch with `pgrep -f "arch_run.py run"`, and this process is
    not started as arch_run.py; count2.sh gives it the label `arch_run.py run (tier 2)` so that both of them see it as the batch it is."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] == "--process-label":
            i += 2
            continue
        out.append(argv[i])
        i += 1
    return out


def main(argv=None):
    argv = strip_label(list(sys.argv[1:] if argv is None else argv))
    if len(argv) < 3 or argv[0] not in ("plan", "run") or argv[1] != "--step" or argv[2] not in STEPS:
        raise SystemExit(__doc__)
    cmd, step, rest = argv[0], argv[2], argv[3:]
    args = runner_args(step, cmd, rest)
    apply(step)
    sys.argv = [sys.argv[0]] + args
    R.main()


if __name__ == "__main__":
    main()
