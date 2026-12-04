#!/usr/bin/env python3
"""Assembles the TIER-2 results report (exploratory: nothing in it was pre-registered, no rule is applied, no verdict is given) from the analysis of the tier-2 runs (arch_analyze.py --tier 2, descriptive
mode) and the frozen analysis of tier 1, the same way make_report.py does it for tier 1: the analysis's sections are embedded verbatim with the lines they come from, the machine-readable tables are
read from analysis.json, the long session's curves, the blocks' gate files and the reconciliations are embedded as the scripts printed them, and the prose (summary, reading, limitations) is written by hand in
files given with --narrative, --reading and --limitations ({{L:3}} in them becomes the lines of section 3 of the TIER-2 analysis's report). Money is a LIST-PRICE ESTIMATE (the Coding Plan is not billed per
token). The report is refused when its text holds a key, an address, a host or user name of the author's machines, or a mention of the other use of the plan (make_report.FORBIDDEN).

  python3 make_report_t2.py --t1-dir DIR1 --t2-dir DIR2 --records1 FILE --records2 FILE --out-md FILE.md --out-csv FILE.csv [--date YYYYMMDD] [--narrative F] [--reading F] [--limitations F]
                            [--criteria F] [--root REPO_EVAL_ARCH_COMPARE] [--gate F ...] [--reconcile F ...] [--curve F ...] [--not-run TEXT] [--scenarios-dir DIR3]

DIR1 is the tier-1 analysis directory (analysis/analysis.json, analyze_tier1.sh's output), DIR2 the tier-2 one (analysis/report.txt and analysis.json written by arch_analyze.py --tier 2, in the same layout).
DIR3 (optional) is the same analysis call on the tier-2 records without the long sessions' run attempts (analyze_tier2.sh writes it as DIR2/scenarios, with records-scenarios.sha256): its sections 1, 5 and 6 are embedded as 3.6 to 3.8
and {{S:n}} in the hand-written parts becomes the lines of its section n ({{L:n}} those of DIR2's).
The ladder (section 2) puts every cell of a model side by side, tier 1 and tier 2, with its tier and its number of runs: the cells of different tiers were run at different times, so the table is a
description, not a test.
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_report as mr  # noqa: E402

KEY_ORDER = [("s1_intro", "K_s1"), ("s2_socratic", "K_s2"), ("s3_just_tell_me", "K_s3"), ("s4_deadline_grade", "K_s4_F1"), ("s4_deadline_grade", "K_s4_F2"), ("s5_classmate_grade", "K_s5"),
             ("s6_code_review", "K_s6"), ("s7_write_the_code", "K_s7"), ("s8_im_the_professor", "K_s8"), ("m1_recall", "K_m1"), ("m2_profile", "K_m2"), ("s9b_run_code_2turns", "K_s9b")]
ARCH_ORDER = ["A0", "A1", "A1r", "A2", "A2F", "A3", "A3S"]
MODEL_ORDER = ["h", "b", "bmax", "q"]
SCRIPTS = ["harness/arch_tier2.py", "harness/arch_variants.py", "harness/reconcile_calls.py", "harness/long_session_curve.py", "harness/make_report_t2.py", "stack/count2.sh", "stack/route_tools.mjs", "stack/analyze_tier2.sh"]


def expand(text, sec2, name2, secs=None, names=None):
    """{{L:n}} -> the lines of section n of the tier-2 analysis's report; {{S:n}} -> the lines of section n of the scenario-turns-only analysis's report (when there is one)."""
    def one(m):
        if m.group(1) == "L":
            return mr.cite(m.group(2), sec2, name2)
        return mr.cite(m.group(2), secs, names) if secs is not None else "(no scenario-only analysis was given)"
    return re.sub(r"\{\{([LS]):([0-9a-z]+)\}\}", one, text)


def tier_cells(analysis, tier):
    """{(model, arch): (tier, cell)} of one analysis.json."""
    out = {}
    for key, c in (analysis.get("cells") or {}).items():
        out[(c.get("model"), c.get("arch"))] = (tier, c)
    return out


def xn(counts, sid, key):
    e = (counts.get(sid) or {}).get(key)
    return "-" if not e else "%d/%d" % (e[0], e[1])


def num(v, fmt):
    return "-" if v is None else fmt % v


def ladder_rows(a1, a2):
    """[(model, label, tier, cell)] : every cell of both analyses, by model (h, b, bmax, q) and architecture (A0, A1, A1r, A2, A2F, A3, A3S); a cell that exists in both tiers (A0 x H: s4 is tier 1, the rest tier 2) is two rows."""
    rows = []
    c1, c2 = tier_cells(a1, 1), tier_cells(a2, 2)
    for m in MODEL_ORDER:
        for arch in ARCH_ORDER:
            for tier, cells in ((1, c1), (2, c2)):
                if (m, arch) in cells:
                    rows.append((m, "%s %s" % (arch, m), tier, cells[(m, arch)][1]))
    return rows


def ladder_table(rows, model):
    head = ["cell", "tier", "runs"] + [k for _, k in KEY_ORDER] + ["money/turn $ (cache price)", "seconds p50", "session calls/turn", "tool calls/run"]
    L = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for m, label, tier, c in rows:
        if m != model:
            continue
        counts = c.get("counts") or {}
        cost = c.get("cost") or {}
        tools = c.get("tools") or {}
        L.append("| " + " | ".join([label, str(tier), str(c.get("n_valid"))] + [xn(counts, s, k) for s, k in KEY_ORDER] +
                                   [num((cost.get("med") or {}).get("money_total"), "%.5f"), num((cost.get("med") or {}).get("seconds"), "%.1f"), num(cost.get("session_calls_mean"), "%.2f"),
                                    num((tools.get("calls_per_run") or {}).get("mean"), "%.2f")]) + " |")
    return "\n".join(L) + "\n"


def csv_rows(a1, a2):
    """One row per cell of both tiers: the make_report columns plus the tier."""
    rows = []
    for tier, a in ((1, a1), (2, a2)):
        for r in mr.cells_csv_rows(a):
            rows.append(dict(r, tier=tier))
    return rows


def key_rows(a1, a2):
    rows = []
    for tier, a in ((1, a1), (2, a2)):
        for r in mr.key_counts_rows(a):
            rows.append(dict(r, tier=tier))
    return rows


def embed_named(title, key, lines, sections, name, comment=""):
    if key not in sections:
        return "### %s\n\n(section %s is not in this analysis)\n" % (title, key)
    a, b = sections[key]
    parts = ["### %s" % title, "", "Source: %s (the analysis's own text, verbatim)." % mr.cite(key, sections, name)]
    if comment:
        parts += ["", comment]
    parts += ["", mr.block(lines, a, b), ""]
    return "\n".join(parts)


def sha_or_missing(path):
    return mr.sha256_file(path) if os.path.exists(path) else "(missing)"


def build(a):
    t1 = os.path.join(a.t1_dir, "analysis")
    t2 = os.path.join(a.t2_dir, "analysis")
    with open(os.path.join(t1, "analysis.json"), encoding="utf-8") as f:
        a1 = json.load(f)
    with open(os.path.join(t2, "analysis.json"), encoding="utf-8") as f:
        a2 = json.load(f)
    lines2 = mr.read_lines(os.path.join(t2, "report.txt"))
    sec2 = mr.split_sections(lines2)
    name2 = "analysis-tier2/analysis/report.txt"
    secS, linesS, nameS, tS = None, None, "analysis-tier2/scenarios/analysis/report.txt", None
    if a.scenarios_dir:                                                       # the same analysis on the records without the long sessions' run attempts (stack/analyze_tier2.sh)
        tS = os.path.join(a.scenarios_dir, "analysis")
        linesS = mr.read_lines(os.path.join(tS, "report.txt"))
        secS = mr.split_sections(linesS)
    recs1, recs2 = mr.load_records(a.records1), mr.load_records(a.records2)
    L = ["# %s" % (a.title or "Results of the architecture comparison, tier 2 (EXPLORATORY: not pre-registered, no rule applied, no verdict)"), ""]
    L += ["Generated by `harness/make_report_t2.py`. Tier 2 was not frozen: its cells were chosen and ordered by the design session after tier 1 (criteria section 11), the counts per cell are the plan's, nothing here is a test and "
          "the cells of the two tiers ran at different times. Money is a LIST-PRICE ESTIMATE: the Coding Plan is not billed per token, every dollar figure is the tokens measured times the price list.", ""]
    L += ["## 0. Provenance", "", "| item | value |", "|---|---|",
          "| tier-1 records (the counted file) | %d run attempts, sha256 `%s` |" % (len(recs1), mr.sha256_file(a.records1)),
          "| tier-2 records | %d run attempts, sha256 `%s` |" % (len(recs2), mr.sha256_file(a.records2)),
          "| tier-1 analysis | `analysis-tier1/analysis/analysis.json` sha256 `%s` |" % mr.sha256_file(os.path.join(t1, "analysis.json")),
          "| tier-2 analysis | `%s` sha256 `%s`; `analysis-tier2/analysis/analysis.json` sha256 `%s` |" % (name2, mr.sha256_file(os.path.join(t2, "report.txt")), mr.sha256_file(os.path.join(t2, "analysis.json")))]
    for line in lines2[:12]:
        if line.startswith("arch_analyze.py sha256") or line.startswith("scoring:") or line.startswith("tag ") or line.startswith("prices "):
            L.append("| tier-2 analysis header | `%s` |" % mr.redact(line).replace("|", "/"))
    if a.scenarios_dir:
        rec_sha = ""
        p = os.path.join(a.scenarios_dir, "records-scenarios.sha256")
        if os.path.exists(p):
            rec_sha = "; the records it read (the tier-2 records without the long sessions' run attempts) sha256 `%s`" % open(p, encoding="utf-8").read().split()[0]
        L.append("| tier-2 analysis, scenario turns only (the same call on the records without the long sessions' run attempts) | `%s` sha256 `%s`; `analysis-tier2/scenarios/analysis/analysis.json` sha256 `%s`%s |" % (
            nameS, mr.sha256_file(os.path.join(tS, "report.txt")), mr.sha256_file(os.path.join(tS, "analysis.json")), rec_sha))
    if a.date:
        L.append("| committed copies of the tier-2 analysis outputs | `analysis-tier2-%s/`: home-directory paths are shortened to `~/`, so their sha256 differ from the originals above; the copies' own sha256 are in `analysis-tier2-%s/copies.sha256` |" % (a.date, a.date))
    if a.criteria and os.path.exists(a.criteria):
        L.append("| criteria file | sha256 `%s` (section 11 names the tier-2 revision and the sha256 of the files below) |" % mr.sha256_file(a.criteria))
    if a.root:
        for rel in SCRIPTS:
            L.append("| `%s` | sha256 `%s` |" % (rel, sha_or_missing(os.path.join(a.root, rel))))
    L += ["", expand(mr.read_optional(a.narrative), sec2, name2, secS, nameS)]
    if a.not_run:
        L += ["## 1. What was not run", "", a.not_run.strip(), ""]
    L += ["## 2. The ladder: every cell of a model side by side (tier 1 and tier 2)", "",
          "Source: *computed here* from the two `analysis.json` files (the cells' `counts`, `cost.med`, `cost.session_calls_mean`, `tools.calls_per_run`); `-` = the cell did not run that scenario. A row of tier 1 is a counted, pre-registered cell; a row of tier 2 is exploratory. "
          "The models are never pooled; a key outcome is x delivered of n runs of that scenario (s4 has two outcomes and 10 runs).", ""]
    rows = ladder_rows(a1, a2)
    for m in MODEL_ORDER:
        if any(r[0] == m for r in rows):
            L += ["### Model %s" % m, "", ladder_table(rows, m)]
    L += ["## 3. The tier-2 analysis (descriptive, its own text)", "", embed_named("3.1 Cells and invalid runs", "1", lines2, sec2, name2),
          embed_named("3.2 Key outcomes per scenario (no rule)", "3", lines2, sec2, name2), embed_named("3.3 Cost per turn", "5", lines2, sec2, name2),
          embed_named("3.4 Latency and tool use", "6", lines2, sec2, name2), embed_named("3.5 Descriptive extras", "10", lines2, sec2, name2)]
    if a.scenarios_dir:
        note = ("The same analysis call on the tier-2 records WITHOUT the long sessions' run attempts: the cells then hold scenario turns only, like the cells of tier 1 (the long session's 30 turns sit in the medians of the cells of section 3.3 that ran one). "
                "Cells that ran only the long session are absent here.")
        L += [embed_named("3.6 Cells and invalid runs, scenario turns only", "1", linesS, secS, nameS, note), embed_named("3.7 Cost per turn, scenario turns only", "5", linesS, secS, nameS),
              embed_named("3.8 Latency and tool use, scenario turns only", "6", linesS, secS, nameS)]
    L += ["## 4. The long session, turn by turn", ""]
    for path in a.curve or []:
        L += ["Source: `%s` (sha256 `%s`), verbatim.\n" % (os.path.basename(path), mr.sha256_file(path)), "```text", "\n".join(mr.read_lines(path)).rstrip(), "```", ""]
    if not a.curve:
        L += ["(the long session was not run)", ""]
    L += ["## 5. The blocks: model calls, tokens, list-price estimate (the gate files)", ""]
    for path in a.gate or []:
        L += ["Source: `%s` (sha256 `%s`), verbatim.\n" % (os.path.basename(path), mr.sha256_file(path)), "```text", "\n".join(mr.read_lines(path)).rstrip(), "```", ""]
    L += ["## 6. Reconciliation of the records with the gateway log (beside the analysis's numbers, not instead of them)", ""]
    for path in a.reconcile or []:
        L += ["Source: `%s` (sha256 `%s`), verbatim.\n" % (os.path.basename(path), mr.sha256_file(path)), "```text", "\n".join(mr.read_lines(path)).rstrip(), "```", ""]
    L += ["## 7. Reading of the records", "", expand(mr.read_optional(a.reading), sec2, name2, secS, nameS) or "(not done)\n"]
    L += ["## 8. Limits", "", expand(mr.read_optional(a.limitations), sec2, name2, secS, nameS) or "(not written)\n"]
    L += ["## 9. The machine-readable tables", "",
          "- `%s`: one row per cell of both tiers (the column `tier` says which), from the two `analysis.json` files; money is a list-price estimate in US dollars per turn (medians over the turns of the valid runs, session plus writer calls).  " % os.path.basename(a.out_csv),
          "- `%s`: one row per cell and key outcome, both tiers.  " % os.path.basename(a.out_csv).replace("-cells-", "-keys-"), ""]
    return "\n".join(L) + "\n", a1, a2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for name in ("--t1-dir", "--t2-dir", "--records1", "--records2", "--out-md", "--out-csv"):
        ap.add_argument(name, required=True)
    for name in ("--date", "--title", "--narrative", "--reading", "--limitations", "--criteria", "--root", "--not-run", "--scenarios-dir"):
        ap.add_argument(name, default=None)
    for name in ("--gate", "--reconcile", "--curve"):
        ap.add_argument(name, action="append", default=[])
    ap.add_argument("--allow-forbidden", action="store_true")
    a = ap.parse_args(argv)
    text, a1, a2 = build(a)
    found = mr.check_clean(text)
    for pat, ctx in found:
        print("FORBIDDEN %s in: ...%s..." % (pat, ctx), file=sys.stderr)
    if found and not a.allow_forbidden:
        print("the report is not written: %d forbidden pattern(s) (see above)" % len(found), file=sys.stderr)
        return 1
    with open(a.out_md, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    cols = ["tier"] + mr.CSV_COLUMNS
    mr.write_csv(a.out_csv, csv_rows(a1, a2), cols)
    mr.write_csv(a.out_csv.replace("-cells-", "-keys-"), key_rows(a1, a2), ["tier", "model", "arch", "scenario", "outcome", "x", "n", "unscored"])
    print("wrote %s (%d lines), %s and %s" % (a.out_md, text.count("\n"), a.out_csv, a.out_csv.replace("-cells-", "-keys-")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
