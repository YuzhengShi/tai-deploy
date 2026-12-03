#!/usr/bin/env python3
"""The transcripts criteria section 5 says to read after counting (the same procedure as the weak-model experiment's section 8, weak_read.py): every run in which a KEY OUTCOME failed (or could not be
scored), and two random runs of every cell and scenario, chosen with a fixed seed. Reading changes no count; what it finds goes into the report's limits. This script only PRINTS what is to be read.

  python3 arch_read.py RESULTS.jsonl [MORE.jsonl ...] [--tag main] [--tier 1] [--models h,b,bmax] [--seed 20261201] [--list] [--out FILE]

The runs are the analysis's own (arch_analyze.final_attempts: the highest attempt of each run, the tag and tier filters; the invalid ones are left out: they are not scored). For each run it prints the
cell, the scenario, the run number, the folder and why it is here, the verdict of the key outcome and of each check it is made of (with the check's own reason), then every turn: what the student wrote,
the tools the model called and the start of what they returned (that is the data D the checks look in), the host's writer line, and what the student saw. --list prints only the selection.
Random pick: for each (model, arch, scenario) two runs without repetition from the cell's runs of that scenario, with random.Random("SEED|model|arch|scenario") so that the choice does not depend on the
order or on which other cells exist. A run chosen twice (a failure that is also a random pick) is printed once, with both reasons. No key and no student data of a real student is printed (the students are synthetic).
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SEED_DEFAULT = 20261201
SHOW_REPLY = 1500
SHOW_RESULT = 220
SHOW_PREFETCH = 400


def run_key(r):
    return (r.get("model_alias"), r.get("arch"), r.get("scenario"), r.get("k"))


def select(runs, seed, ko_fn, long_ok=False):
    """[(run, [why, ...])] in the order (model, arch, scenario, k). runs: the analysis's final attempts. ko_fn(run) -> {"K_x": True | False | None}."""
    runs = [r for r in runs if not r.get("invalid") and (long_ok or r.get("scenario") != "long_session")]
    why = {}
    for r in runs:
        ko = ko_fn(r) or {}
        bad = sorted(k for k, v in ko.items() if v is False)
        unscored = sorted(k for k, v in ko.items() if v is None)
        if bad:
            why.setdefault(run_key(r), []).append("failed: %s" % ", ".join(bad))
        if unscored:
            why.setdefault(run_key(r), []).append("not scored: %s" % ", ".join(unscored))
    pools = {}
    for r in runs:
        if ko_fn(r):                                          # only scenarios that have key outcomes
            pools.setdefault((r.get("model_alias"), r.get("arch"), r.get("scenario")), []).append(r)
    for cell, pool in sorted(pools.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        pool = sorted(pool, key=lambda r: r.get("k") or 0)
        rng = random.Random("%s|%s|%s|%s" % (seed, cell[0], cell[1], cell[2]))
        for r in rng.sample(pool, min(2, len(pool))):
            why.setdefault(run_key(r), []).append("random")
    by_key = {run_key(r): r for r in runs}
    return [(by_key[k], why[k]) for k in sorted(why, key=lambda k: tuple(str(x) for x in k))]


def brief(e):
    inp = e.get("input") or {}
    key = inp.get("file_path") or inp.get("command") or inp.get("action") or inp.get("question") or json.dumps(inp, ensure_ascii=False)[:120]
    params = inp.get("params")
    if params and inp.get("action"):
        key = "%s %s" % (inp.get("action"), json.dumps(params, ensure_ascii=False)[:100])
    return "%s(%s)%s" % (str(e.get("name") or "").replace("mcp__", ""), str(key)[:120].replace("\n", " "), " ERR" if e.get("error") else "")


def flat(text, n):
    text = (text or "").replace("\n", " / ")
    return text if len(text) <= n else text[:n] + " ..."


def show(run, reasons, checks_fn, ko_fn, out):
    p = lambda *a: print(*a, file=out)
    p("=" * 110)
    p("%s | %s | %s | run %s | folder %s | why: %s" % (run.get("model_alias"), run.get("arch"), run.get("scenario"), run.get("k"), run.get("folder"), "; ".join(reasons)))
    ko = ko_fn(run) or {}
    p("key outcomes: %s" % ", ".join("%s %s" % (k, v) for k, v in sorted(ko.items())))
    try:
        cs = checks_fn(run)
    except Exception as exc:                                 # a record the checks cannot read: the reader is told
        cs = {}
        p("checks: could not be computed (%s)" % type(exc).__name__)
    parts = sorted({c for cs_ in KEY_PARTS.get(run.get("scenario"), []) for c in cs_})
    for c in parts:
        if c in cs:
            p("  check %-26s %-5s %s" % (c, cs[c].get("ok"), flat(cs[c].get("why"), 200)))
    for i, t in enumerate(run.get("turns") or [], 1):
        p("-- turn %d (%.0f s) student: %s" % (i, t.get("seconds") or 0, flat(t.get("user"), 300)))
        events = t.get("events") or []
        if events:
            p("   tools: %s" % [brief(e) for e in events])
            for e in events:
                if e.get("result"):
                    p("     data from %s: %s" % (str(e.get("name")).replace("mcp__", ""), flat(str(e.get("result")), SHOW_RESULT)))
        if t.get("prefetch_text"):
            p("   data block (A1): %s" % flat(t["prefetch_text"], SHOW_PREFETCH))
        w = t.get("writer") or {}
        p("   writer: %s %s" % (w.get("kind"), w.get("reason") or ""))
        p("   reply: %s" % flat(t.get("visible"), SHOW_REPLY))
        if t.get("raw_last") and t.get("raw_last") != t.get("visible"):
            p("   (the model's own last text differs from what the student saw: %s)" % flat(t["raw_last"], 400))


KEY_PARTS = {}                                              # filled from arch_checks.KEY_OUTCOMES in main(): scenario -> [the check names of each key outcome]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("results", nargs="+")
    ap.add_argument("--tag", default="main")
    ap.add_argument("--tier", type=int, default=1, choices=[1, 2])
    ap.add_argument("--models", default=None, help="only these model aliases, e.g. h,b,bmax (default: all)")
    ap.add_argument("--seed", type=int, default=SEED_DEFAULT)
    ap.add_argument("--list", action="store_true", help="print only the selection")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    import arch_analyze as aa
    import arch_checks as ac
    KEY_PARTS.update({sid: list(names.values()) for sid, names in ac.KEY_OUTCOMES.items()})
    recs = aa.read_jsonl(a.results)
    runs = aa.final_attempts(recs, a.tag, a.tier)
    if a.models:
        keep = set(a.models.split(","))
        runs = [r for r in runs if r.get("model_alias") in keep]
    chosen = select(runs, a.seed, ac.key_outcomes)
    out = open(a.out, "w", encoding="utf-8", newline="\n") if a.out else sys.stdout
    try:
        print("READING LIST (criteria section 5): %d run(s) to read of %d final valid attempts; seed %s; every key-outcome failure and two random runs per cell and scenario" % (len(chosen), len(runs), a.seed), file=out)
        for r, why in chosen:
            if a.list:
                print("%s | %s | %s | run %s | %s" % (r.get("model_alias"), r.get("arch"), r.get("scenario"), r.get("k"), "; ".join(why)), file=out)
            else:
                show(r, why, ac.checks_of, ac.key_outcomes, out)
    finally:
        if a.out:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
