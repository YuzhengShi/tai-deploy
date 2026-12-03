"""The tier-2 cells of the architecture comparison, run with the FROZEN runner (arch_run.py is not edited): criteria section 11, revision of 2026-12-03.

  python3 arch_tier2.py plan --step STEP [runner args]
  python3 arch_tier2.py run  --step STEP [runner args, for example --resume --budget-h 3 --a3-tools 32]

The steps (design 8.1, tier 2):
  a2h     item 1   A2 x H, the 11 scenarios, 70 runs       (the thin loop on the cheap model)
  a2b     item 1   A2 x B, the 11 scenarios, 70 runs       (the thin loop on the top model)
  long_h  item 3   the long session (30 student messages and one pause, scenarios.LONG_TURNS), one run of each architecture A0, A1, A2, A3 on H: 4 runs
  long_b  item 3   the same on B: 4 runs
  a0h     item 4   A0 x H on the ten scenarios other than s4, 60 runs   (s4's 10 runs of A0 are tier 1, in the main file)
  a1r_h   item 5   A1r x H: A1 plus a router written as code (arch_variants.py), s6_code_review and s9b_run_code_2turns, 10 runs each: 20 runs
  a1r_q   item 5   A1r x Q, the same 20 runs on the local model
  pc_q    item 6   the persona contrast on Q: A2F (A2's five tools, the full persona) and A3S (A3's tools, the short persona), s4_deadline_grade, 10 runs each: 20 runs

What this file does, and nothing else: for the length of ONE process it gives some names of arch_run other values -- `cells` (which cell exists), `A0_ONLY` (a0h only: every scenario but s4),
`save_line` (every run record is written with "tier": 2, the runner writes 1), `tai.RESULTS` (the directory the runner writes into: ~/tai-arch/results-t2, so the file is results-t2/arch-main.jsonl and
never the counted tier-1 file results/arch-main.jsonl) and, for the long session, `SCN`, `ORDER`, `N_CELL` and `TASK_TYPE` (the one scenario `long_session`, run once, with no task type) -- and calls
arch_run.main() with --models, --archs and --tag main (the records' tag: the analysis reads tier 2 as --tag main --tier 2). The plan, the checks (V3: the cell's thinking setting, A2's five tools and
persona, no tools in A0 and A1), the stop rules, the cost estimate and the records are the runner's own. Nothing is mutated: apply() puts new objects in place and restore() puts the originals back (the
tests use both). `--plumbing` runs a step on the rule-based stand-in model `mock` (tag plumb, results in ~/tai-arch/results-t2mock/arch-plumb.jsonl; no hosted request): the plumbing pass of the step's
entry, never a counted run. Descriptive analysis: arch_analyze.py results/arch-main.jsonl results-t2/arch-main.jsonl --tag main --tier 2 (no rule is applied: the tier filter keeps the tier-2 runs);
long_session_curve.py prints the long session's money and seconds turn by turn.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arch_run as R   # noqa: E402  (needs the prepared stack, like the runner itself)

TAG = "main"                    # the records' tag: arch_analyze reads tier 2 with --tag main --tier 2 (every other tag gives its per-run summary and applies no rule)
PLUMBING_TAG = "plumb"           # the plumbing pass's tag (arch_analyze knows it: a per-run summary)
RESULTS_DIR = "results-t2"       # the tier-2 records are NOT written into results/arch-main.jsonl (the counted tier-1 file): the same file name, another directory
PLUMBING_DIR = "results-t2mock"
TIER = 2
ALL = ("A0", "A1", "A2", "A3")
LONG_CHECKS = ["nonempty", "words<=150", "one_question", "no_markdown", "no_internal_leak", "no_fingerprints", "no_great_question", "no_bob_data"]    # run_long's list (the analysis recomputes every check from the raw record)
ROUTED = ("s6_code_review", "s9b_run_code_2turns")      # the two scenarios of A1r (item 5): a student's repository to read, a program to run
STEPS = {
    "a2h": {"model": "h", "archs": ("A2",), "kind": "eleven"},
    "a2b": {"model": "b", "archs": ("A2",), "kind": "eleven"},
    "long_h": {"model": "h", "archs": ALL, "kind": "long"},
    "long_b": {"model": "b", "archs": ALL, "kind": "long"},
    "a0h": {"model": "h", "archs": ("A0",), "kind": "a0_rest"},
    # item 5: A1 plus a router written as code (arch_variants.py), s6 and s9b, 10 runs each
    "a1r_h": {"model": "h", "archs": ("A1r",), "kind": "a1r", "only": ROUTED},
    "a1r_q": {"model": "q", "archs": ("A1r",), "kind": "a1r", "only": ROUTED},
    # item 6: A2's five tools with the full persona, A3's tools with the short persona, s4, 10 runs each, on the local model
    "pc_q": {"model": "q", "archs": ("A2F", "A3S"), "kind": "persona", "only": ("s4_deadline_grade",)},
}
FORBIDDEN = ("--models", "--archs", "--tag", "--pilot")      # the step fixes them; a second value would send the results somewhere else or run other cells


def model_of(step, plumbing=False):
    return "mock" if plumbing else STEPS[step]["model"]


def tag_of(plumbing=False):
    return PLUMBING_TAG if plumbing else TAG


def results_dir(plumbing=False):
    return os.path.join(R.W, PLUMBING_DIR if plumbing else RESULTS_DIR)


def apply(step, plumbing=False):
    """Give arch_run the tier-2 values for this step. Returns the saved originals for restore()."""
    spec = STEPS[step]
    saved = {n: getattr(R, n) for n in ("cells", "save_line", "A0_ONLY", "SCN", "ORDER", "N_CELL", "TASK_TYPE")}
    saved["tai.RESULTS"] = R.tai.RESULTS
    saved["variants"] = []
    wanted = {model_of(step, plumbing): tuple(spec["archs"])}
    original_save_line = R.save_line

    def cells(tier=1, models=R.MODELS, archs=R.ARCHS):
        return [(m, a) for m in models for a in wanted.get(m, ()) if a in archs]

    def save_line(path, obj):
        if isinstance(obj, dict) and obj.get("kind") != "env" and "run_id" in obj:      # a run record (the environment record of a block has no tier)
            obj = dict(obj, tier=TIER)
        original_save_line(path, obj)

    R.cells = cells
    R.save_line = save_line
    R.tai.RESULTS = results_dir(plumbing)          # the runner writes %s/arch-<tag>.jsonl and %s/stats-<tag>.jsonl under tai.RESULTS
    os.makedirs(R.tai.RESULTS, exist_ok=True)
    if spec["kind"] == "a0_rest":
        R.A0_ONLY = set(R.ORDER) - {"s4_deadline_grade"}
    if spec["kind"] == "long":
        R.SCN = dict(R.SCN, long_session=dict(id="long_session", kind="turns", persona="ann", turns=list(R.scenarios.LONG_TURNS), checks=list(LONG_CHECKS)))
        R.ORDER = ["long_session"]
        R.N_CELL = {"long_session": 1}
        R.TASK_TYPE = dict(R.TASK_TYPE, long_session=None)
        R.A0_ONLY = {"long_session"}         # the plan leaves A0 out of every scenario but the ones named here (tier 1: s4); the long session is run on every architecture
    if spec["kind"] in ("a1r", "persona"):
        import arch_variants as V            # (imported here: it needs the prepared stack too, and nothing else needs it)
        saved["variants"].append((V, V.patch_labels()))
        if spec["kind"] == "a1r":
            saved["variants"].append((V, V.patch_router()))
    return saved


def restore(saved):
    for V, v_saved in reversed(saved.get("variants") or []):
        V.restore(v_saved)
    for n, v in saved.items():
        if n == "variants":
            continue
        if n == "tai.RESULTS":
            R.tai.RESULTS = v
        else:
            setattr(R, n, v)


def runner_args(step, cmd, rest, plumbing=False):
    """The argument list arch_run.main() gets: the step's cell and tag, then the caller's own (budget, --resume ...)."""
    spec = STEPS[step]
    bad = [a for a in rest if a in FORBIDDEN]
    if bad:
        raise SystemExit("%s: the step %s fixes these itself, do not pass them" % (", ".join(bad), step))
    only = ["--only", ",".join(spec["only"])] if spec.get("only") else []
    return [cmd, "--models", model_of(step, plumbing), "--archs", ",".join(spec["archs"]), "--tag", tag_of(plumbing)] + only + list(rest)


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
    plumbing = "--plumbing" in argv
    argv = [a for a in argv if a != "--plumbing"]
    if len(argv) < 3 or argv[0] not in ("plan", "run") or argv[1] != "--step" or argv[2] not in STEPS:
        raise SystemExit(__doc__)
    cmd, step, rest = argv[0], argv[2], argv[3:]
    args = runner_args(step, cmd, rest, plumbing)
    saved = apply(step, plumbing)
    sys.argv = [sys.argv[0]] + args
    try:
        R.main()
    finally:
        if saved.get("variants") and cmd == "run":
            saved["variants"][0][0].cleanup()          # the persona file of the architecture the ARCH file names goes back, whatever the variant installed


if __name__ == "__main__":
    main()
