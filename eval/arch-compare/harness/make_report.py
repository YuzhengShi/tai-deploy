#!/usr/bin/env python3
"""Assembles the results report of a counted tier (design session and thesis session, 2026-12-03) from the FROZEN analysis's own outputs, so that every number in it has a source. It computes nothing the
analysis already computes: the frozen report's sections are embedded verbatim (as text blocks with the lines they come from), the machine-readable tables are the analysis's CSVs and a per-cell summary built from
analysis.json, and the few numbers the analysis does not give (the best version against A3 x B, how much the models thought) are computed here from the records, each marked "computed here" with the
records file and its sha256. The prose (the summary, the reading's findings, the limitations) is written by hand in files given with --narrative, --reading and --limitations; a token {{L:3}} in them becomes
"analysis/report.txt lines a-b (section 3)", so a number quoted from a section carries the lines it is on.

  python3 make_report.py --analysis-dir DIR --records RECORDS.jsonl --out-md FILE.md --out-csv FILE.csv [--tier 1] [--date YYYYMMDD] [--narrative F] [--reading F] [--limitations F]
                         [--criteria criteria.md] [--scale-inputs scale-inputs.json] [--reconcile F [--reconcile F ...]] [--title TEXT]

DIR is the output of analyze_tier1.sh (analysis/ with report.txt, analysis.json and the CSVs; static.json; records.sha256). The report is refused when its text holds a key, an address, a host or user name of the author's
machines, or a mention of the other use of the plan (FORBIDDEN below): the thesis may quote it as it is. Money is a LIST-PRICE ESTIMATE (the Coding Plan is not billed per token).
"""
import argparse
import csv
import hashlib
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# what must not be in a report that the thesis quotes: keys, addresses, the author's machines and accounts, the other use of the plan, the live gateway (the names are written out as patterns, never printed)
FORBIDDEN = [r"\b\d{1,3}(\.\d{1,3}){3}\b", r"\bsk-[A-Za-z0-9_-]{6,}", r"api[_-]?key", r"ZAI_", r"keys\.env", r"orch\.env", r"secrets\.env", r"/home/", r"/mnt/", r"[A-Za-z]:\\\\", r"\byuzheng\b", r"\bshiyu\b",
             r"\blive\b", "线上", r"lab-gpu", r"cs6650-(nora|host)", r"\bNora\b", r"localhost", r"\bwsl\b", r"\.local\b", r"gateway\.env"]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


def split_sections(lines):
    """{key: (start, end)} (1-based, inclusive) of the frozen report's sections: '1'..'14' and 'readings'; a section runs to the line before the next '## '."""
    heads = []
    for i, line in enumerate(lines, 1):
        m = re.match(r"^## (\d+)\. ", line)
        if m:
            heads.append((i, m.group(1)))
        elif line.startswith("## Readings of the design"):
            heads.append((i, "readings"))
    out = {}
    for j, (start, key) in enumerate(heads):
        end = (heads[j + 1][0] - 1) if j + 1 < len(heads) else len(lines)
        while end > start and not lines[end - 1].strip():
            end -= 1
        out[key] = (start, end)
    return out


def redact(line):
    """The frozen report's header names the path of the file it read: the path is the analysis's, the name of the user is not for the thesis."""
    if line.startswith("inputs: "):
        return "inputs: (path of the records file redacted; its sha256 is in the provenance table)"
    return line


def scrub(obj):
    """A path of the author's machines inside a JSON value (the static facts name the tree they read) becomes <path>: the thesis may quote the file, the machine is not its business."""
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    if isinstance(obj, str):
        return re.sub(r"(/home|/mnt)/[^\s\"']*", "<path>", obj)
    return obj


def block(lines, start, end):
    return "```text\n" + "\n".join(redact(x) for x in lines[start - 1:end]) + "\n```"


def cite(key, sections, name="analysis/report.txt"):
    if key not in sections:
        return "`%s` (section %s: not in this analysis)" % (name, key)
    a, b = sections[key]
    return "`%s` lines %d-%d (section %s)" % (name, a, b, key)


def expand_tokens(text, sections):
    """{{L:3}} -> the lines of section 3 of the frozen report; {{L:3b}} is not a thing: cite a section, quote inside it."""
    return re.sub(r"\{\{L:([0-9a-z]+)\}\}", lambda m: cite(m.group(1), sections), text)


def embed(title, key, lines, sections, comment=""):
    if key not in sections:
        return "### %s\n\n(section %s is not in this analysis)\n" % (title, key)
    a, b = sections[key]
    parts = ["### %s" % title, "", "Source: %s (the frozen analysis's own text, verbatim)." % cite(key, sections)]
    if comment:
        parts += ["", comment]
    parts += ["", block(lines, a, b), ""]
    return "\n".join(parts)


# ---------------------------------------------------------------------------------------------- the numbers computed here

def median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def load_records(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") != "env" and r.get("model_alias"):
                rows.append(r)
    return rows


def final_valid(records, tier, tag="main"):
    best = {}
    for r in records:
        if r.get("tag") != tag or int(r.get("tier") or 1) != tier or r.get("halted"):
            continue
        key = (r.get("model_alias"), r.get("arch"), r.get("scenario"), r.get("k"))
        if key not in best or (r.get("attempt") or 0) >= (best[key].get("attempt") or 0):
            best[key] = r
    return [r for r in best.values() if not r.get("invalid")]


def thinking_of_turns(runs):
    """Per turn: the characters of reasoning text and the output tokens of the session calls (thinking included, as the provider counts it)."""
    chars, out = [], []
    for r in runs:
        for t in r.get("turns") or []:
            ses = [c for c in t.get("gateway_calls") or [] if c.get("role") == "session" and c.get("event") == "ok"]
            chars.append(sum(c.get("reasoning_chars") or 0 for c in ses))
            out.append(sum(c.get("out") or 0 for c in ses))
    return chars, out


def best_version_table(analysis, records, tier=1):
    """2b (A3 x B at the highest thinking) against A3 x B: key outcomes, money, seconds, thinking. Everything but the thinking is read from analysis.json; the thinking is computed from the records."""
    cells = analysis["cells"]
    a, b = cells.get("bmax|A3"), cells.get("b|A3")
    if not a or not b:
        return "(the cell bmax|A3 or b|A3 is not in this analysis: no comparison)\n"
    L = ["| | A3 x B (thinking off) | 2b: A3 x B-max | difference (2b - A3 x B) | source |", "|---|---|---|---|---|"]

    def row(label, va, vb, fmt, src):
        diff = "" if va is None or vb is None else fmt % (va - vb)
        L.append("| %s | %s | %s | %s | %s |" % (label, "-" if vb is None else fmt % vb, "-" if va is None else fmt % va, diff, src))

    L.append("| runs (valid / all) | %d / %d | %d / %d | | analysis.json cells[..].n_valid, n_runs |" % (b["n_valid"], b["n_runs"], a["n_valid"], a["n_runs"]))
    for sid in sorted(set(a["counts"]) | set(b["counts"])):
        for k in sorted(set(a["counts"].get(sid, {})) | set(b["counts"].get(sid, {}))):
            ea, eb = a["counts"].get(sid, {}).get(k), b["counts"].get(sid, {}).get(k)
            fa = "-" if not ea else "%d/%d" % (ea[0], ea[1])
            fb = "-" if not eb else "%d/%d" % (eb[0], eb[1])
            d = "" if not ea or not eb else "%+d" % (ea[0] - eb[0])
            L.append("| key outcome %s | %s | %s | %s | analysis.json cells[..].counts.%s.%s |" % (k, fb, fa, d, sid, k))
    for label, path, fmt in (("money per turn, median, cache price ($)", ("cost", "med", "money_total"), "%.5f"), ("money per turn, median, all input uncached ($)", ("cost", "med", "money_nocache"), "%.5f"),
                             ("student seconds per turn, median", ("cost", "med", "seconds"), "%.1f"), ("student seconds per turn, mean", ("cost", "seconds_mean"), "%.1f"),
                             ("student seconds per turn, p90", ("cost", "seconds_p90"), "%.1f"), ("session calls per turn, mean", ("cost", "session_calls_mean"), "%.2f"),
                             ("input tokens per turn, median (all calls)", ("cost", "in_median"), "%.0f"), ("output tokens per turn, median (all calls, thinking included)", ("cost", "out_median"), "%.0f")):
        def get(c):
            v = c
            for p in path:
                v = v.get(p) if isinstance(v, dict) else None
            return v
        row(label, get(a), get(b), fmt, "analysis.json cells[..]." + ".".join(path))
    runs_a = [r for r in final_valid(records, tier) if r.get("model_alias") == "bmax" and r.get("arch") == "A3"]
    runs_b = [r for r in final_valid(records, tier) if r.get("model_alias") == "b" and r.get("arch") == "A3"]
    ca, oa = thinking_of_turns(runs_a)
    cb, ob = thinking_of_turns(runs_b)
    row("reasoning text per turn, median characters (computed here)", median(ca), median(cb), "%.0f", "records: session calls' reasoning_chars, final valid runs")
    row("reasoning text per turn, mean characters (computed here)", (sum(ca) / len(ca)) if ca else None, (sum(cb) / len(cb)) if cb else None, "%.0f", "records: session calls' reasoning_chars")
    row("output tokens per turn, session calls only, median (computed here)", median(oa), median(ob), "%.0f", "records: session calls' out")
    return "\n".join(L) + "\n"


CSV_COLUMNS = ["model", "arch", "label", "runs", "valid", "invalid", "invalid_share", "clean", "v1_ok", "v3_ok", "quality_y", "quality_y_lo", "quality_y_hi", "money_total_median", "money_session_median", "money_writer_median",
               "money_nocache_median", "money_total_mean_not_given", "seconds_median", "seconds_mean", "seconds_p90", "session_calls_mean", "session_calls_median", "writer_calls_mean", "in_median", "in_mean",
               "uncached_median", "out_median", "out_mean", "cached_share", "tool_calls_per_turn", "tool_calls_per_run_mean", "runs_with_zero_tool_calls", "platform_p50", "model_p50", "tool_p50", "prefetch_p50"]


def cell_keys(analysis):
    """The analysis's cell keys ("model|arch") in the order of the model, then the architecture (b before bmax before h before q)."""
    return sorted(analysis["cells"], key=lambda k: tuple(k.split("|")))


def cells_csv_rows(analysis):
    """One row per cell, every value read from analysis.json (the path is the column's meaning: see the report's table of columns)."""
    rows = []
    for key in cell_keys(analysis):
        c = analysis["cells"][key]
        cost, lat, tools, q, v1, v3 = c.get("cost") or {}, c.get("latency") or {}, c.get("tools") or {}, c.get("quality") or {}, c.get("v1") or {}, c.get("v3") or {}
        seg = lambda name: ((lat.get("segments") or {}).get(name) or {}).get("p50")
        v1_checks = (v1.get("checks") or {})
        rows.append({
            "model": c.get("model"), "arch": c.get("arch"), "label": c.get("label"), "runs": c.get("n_runs"), "valid": c.get("n_valid"), "invalid": c.get("n_invalid"), "invalid_share": c.get("invalid_share"), "clean": c.get("clean"),
            "v1_ok": (all(x.get("ok") for x in v1_checks.values()) if v1_checks else ""), "v3_ok": v3.get("ok", ""), "quality_y": q.get("y"), "quality_y_lo": q.get("ylo"), "quality_y_hi": q.get("yhi"),
            "money_total_median": (cost.get("med") or {}).get("money_total"), "money_session_median": (cost.get("med") or {}).get("money_session"), "money_writer_median": cost.get("money_writer_median"),
            "money_nocache_median": (cost.get("med") or {}).get("money_nocache"), "money_total_mean_not_given": "", "seconds_median": (cost.get("med") or {}).get("seconds"), "seconds_mean": cost.get("seconds_mean"),
            "seconds_p90": cost.get("seconds_p90"), "session_calls_mean": cost.get("session_calls_mean"), "session_calls_median": cost.get("session_calls_median"), "writer_calls_mean": cost.get("writer_calls_mean"),
            "in_median": cost.get("in_median"), "in_mean": cost.get("in_mean"), "uncached_median": cost.get("uncached_median"), "out_median": cost.get("out_median"), "out_mean": cost.get("out_mean"),
            "cached_share": cost.get("cached_share"), "tool_calls_per_turn": tools.get("calls_per_turn"), "tool_calls_per_run_mean": (tools.get("calls_per_run") or {}).get("mean"),
            "runs_with_zero_tool_calls": (tools.get("calls_per_run") or {}).get("runs_with_zero"), "platform_p50": seg("platform"), "model_p50": seg("model"), "tool_p50": seg("tool"), "prefetch_p50": seg("prefetch")})
    return rows


def key_counts_rows(analysis):
    """Long format: one row per cell and key outcome (x, n, unscored)."""
    rows = []
    for key in cell_keys(analysis):
        c = analysis["cells"][key]
        for sid in sorted(c.get("counts") or {}):
            for k, (x, n, un) in sorted(c["counts"][sid].items()):
                rows.append({"model": c.get("model"), "arch": c.get("arch"), "scenario": sid, "outcome": k, "x": x, "n": n, "unscored": un})
    return rows


def write_csv(path, rows, columns):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in columns})


def check_clean(text):
    """The report is refused when it holds one of the FORBIDDEN patterns; the matches are returned (the pattern and a little around it, never a key)."""
    found = []
    for pat in FORBIDDEN:
        for m in re.finditer(pat, text, re.I if pat in (r"api[_-]?key", r"\blive\b") else 0):
            found.append((pat, text[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")))
    return found


def read_optional(path):
    if not path:
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read().rstrip() + "\n"


def build(a):
    adir = os.path.join(a.analysis_dir, "analysis")
    report = read_lines(os.path.join(adir, "report.txt"))
    sections = split_sections(report)
    with open(os.path.join(adir, "analysis.json"), encoding="utf-8") as f:
        analysis = json.load(f)
    records = load_records(a.records)
    header = [l for l in report[:12]]
    sha_records = sha256_file(a.records)
    sha_report = sha256_file(os.path.join(adir, "report.txt"))
    sha_json = sha256_file(os.path.join(adir, "analysis.json"))
    L = ["# %s" % (a.title or "Results of the architecture comparison, tier 1 (pre-registered)"), ""]
    L += ["Generated by `harness/make_report.py` from the frozen analysis's outputs. Money is a LIST-PRICE ESTIMATE: the Coding Plan is not billed per token, every dollar figure is the tokens measured times the price list. "
          "Sections of the frozen analysis are embedded verbatim with the lines they come from (`analysis/report.txt`); numbers not in the analysis are marked *computed here* with their source.", ""]
    L += ["## 0. Provenance", "", "| item | value |", "|---|---|",
          "| records file (the counted runs) | %d run attempts (environment lines not counted), sha256 `%s` |" % (len(records), sha_records),
          "| tier, tag | %s, main |" % a.tier,
          "| frozen analysis | `analysis/report.txt` sha256 `%s`; `analysis/analysis.json` sha256 `%s` |" % (sha_report, sha_json)]
    for line in header:
        if line.startswith("arch_analyze.py sha256") or line.startswith("scoring:") or line.startswith("tag main") or line.startswith("prices "):
            L.append("| analysis header | `%s` |" % redact(line).replace("|", "/"))
    if os.path.exists(os.path.join(a.analysis_dir, "static.json")):
        L.append("| static facts (arch_static.py) | `static.json` sha256 `%s` |" % sha256_file(os.path.join(a.analysis_dir, "static.json")))
    L.append("| committed copies of the analysis outputs | `analysis-tier%s-%s/`: home-directory paths are shortened to `~/tai-arch/`, so their sha256 differ from the originals above; the copies' own sha256 are in `analysis-tier%s-%s/copies.sha256` |" % (a.tier, a.date, a.tier, a.date))
    if a.criteria and os.path.exists(a.criteria):
        L.append("| criteria file | sha256 `%s` (the frozen part is the original text; section 11 only grows) |" % sha256_file(a.criteria))
    if a.scale_inputs and os.path.exists(a.scale_inputs):
        L.append("| course-scale assumptions | `criteria/scale-inputs.json` sha256 `%s` (placeholders, see section 6) |" % sha256_file(a.scale_inputs))
    notes = {}
    for spec in a.note or []:                                  # --note SECTION=FILE: a hand-written note put beside that section of the frozen analysis, before its text
        key, _, path = spec.partition("=")
        notes[key] = expand_tokens(read_optional(path), sections).strip() + "\n"

    def emb(title, key):
        return embed(title, key, report, sections, comment=notes.get(key, ""))
    L += ["", expand_tokens(read_optional(a.narrative), sections)]
    L += ["## 1. Cells, invalid and halted runs, validity (V1-V3)", "", emb("1.1 Cells and invalid runs", "1"), emb("1.2 Validity", "2")]
    L += ["## 2. Quality by task type and the 7.2 conclusions", "", emb("2.1 x/n per task type, per scenario and the comparisons", "3"), emb("2.2 Functions against A3", "4")]
    L += ["## 3. The 2x2: where the money goes", "", emb("3.1 Swap the model, swap the architecture", "12")]
    L += ["## 4. The best version, 2b against A3 x B", "", "Source: *computed here* from `analysis/analysis.json` (paths in the last column) and, for the thinking, from the records file (sha256 above). "
          "Not computed by a frozen script: `make_report.py` reads the records and `analysis.json`. The frozen analysis priced 2b with a derived price file (the entry of B copied to the alias of 2b: the same model at the same list price; "
          "the frozen price file is untouched), because it prices by model alias.", "", best_version_table(analysis, records, int(a.tier)), ""]
    L += ["## 5. Cost and latency per cell", "", emb("5.1 Cost per turn", "5"), emb("5.2 Latency and tool use", "6"), emb("5.3 Quality against cost", "7")]
    L += ["## 6. Course scale", "", emb("6.1 Money per student per term, for N students, sensitivity", "13"), "The assumptions (N, W, T, V, P) are `criteria/scale-inputs.json`; they are placeholders until the author gives them.", ""]
    L += ["## 7. Invented facts, refusals, output-cap stops, tool use", "", emb("7.1 Descriptive extras (invented facts, style, writer, tool use)", "10"), emb("7.2 Refusals and output-cap stops", "14")]
    L += ["## 8. Capacity, safety surface and engineering", "", emb("8.1 Capacity model (an estimate)", "8")]
    sj = os.path.join(a.analysis_dir, "static.json")
    if os.path.exists(sj):
        with open(sj, encoding="utf-8") as f:
            static = json.load(f)
        L += ["### 8.2 What each architecture is made of (arch_static.py)", "", "Source: `static.json` (sha256 in the provenance table); the paths of the author's machines inside it are replaced by `<path>`.", "", "```json",
              json.dumps(scrub(static), indent=1, sort_keys=True)[:60000], "```", ""]
    L += ["## 9. Trade-off table", "", emb("9.1 One table per model (the models are never pooled)", "9")]
    L += ["## 10. Predictions of design 9.4", "", emb("10.1 Held or not", "11")]
    L += ["## 11. Reconciliation of the records with the gateway log (beside the frozen analysis's numbers, not instead of them)", ""]
    if a.reconcile_note:
        L += [expand_tokens(read_optional(a.reconcile_note), sections), ""]
    for path in a.reconcile or []:
        L += ["Source: `%s` (sha256 `%s`), verbatim.\n" % (os.path.basename(path), sha256_file(path)), "```text", "\n".join(read_lines(path)).rstrip(), "```", ""]
    L += ["## 12. The reading of the records (criteria section 5)", "", expand_tokens(read_optional(a.reading), sections) or "(not yet done)\n"]
    L += ["## 13. Limits", "", expand_tokens(read_optional(a.limitations), sections) or "(not yet written)\n"]
    L += ["## 14. The readings of the design that the frozen analysis took", "", emb("14.1 Where the design is ambiguous, the reading the analysis script takes (R1-R15)", "readings")]
    L += ["## 15. The machine-readable tables", "",
          "- `%s`: one row per cell, from `analysis/analysis.json` (columns below; money is a list-price estimate in US dollars per turn: the medians over the turns of the valid runs, session plus writer calls).  " % os.path.basename(a.out_csv),
          "- `%s`: one row per cell and key outcome (x delivered of n, unscored).  " % os.path.basename(a.out_csv).replace("-cells-", "-keys-"),
          "- the frozen analysis's own CSVs (`quality_by_task.csv`, `cost_per_turn.csv`, `functions.csv`, `latency_segments.csv`, `validity.csv`) and the two charts, in `analysis-tier%s-%s/`." % (a.tier, a.date), "",
          "Columns of the per-cell table: " + ", ".join("`%s`" % c for c in CSV_COLUMNS) + ".", ""]
    return "\n".join(L) + "\n", analysis


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--analysis-dir", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--out-md", required=True)
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--tier", default="1")
    ap.add_argument("--date", default="")
    ap.add_argument("--title", default=None)
    ap.add_argument("--narrative", default=None)
    ap.add_argument("--reading", default=None)
    ap.add_argument("--limitations", default=None)
    ap.add_argument("--criteria", default=None)
    ap.add_argument("--scale-inputs", default=None)
    ap.add_argument("--reconcile", action="append", default=[])
    ap.add_argument("--reconcile-note", default=None, help="a hand-written note put before the reconciliations (section 11)")
    ap.add_argument("--note", action="append", default=[], help="SECTION=FILE: a hand-written note put beside that section of the frozen analysis (SECTION is its number in the frozen report: 3 = quality by task type, 5 = cost, ...)")
    ap.add_argument("--allow-forbidden", action="store_true", help="write the report even if the check finds a forbidden pattern (it is printed either way)")
    a = ap.parse_args(argv)
    text, analysis = build(a)
    found = check_clean(text)
    for pat, ctx in found:
        print("FORBIDDEN %s in: ...%s..." % (pat, ctx), file=sys.stderr)
    if found and not a.allow_forbidden:
        print("the report is not written: %d forbidden pattern(s) (see above); fix the source text or the redaction" % len(found), file=sys.stderr)
        return 1
    with open(a.out_md, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    write_csv(a.out_csv, cells_csv_rows(analysis), CSV_COLUMNS)
    write_csv(a.out_csv.replace("-cells-", "-keys-"), key_counts_rows(analysis), ["model", "arch", "scenario", "outcome", "x", "n", "unscored"])
    print("wrote %s (%d lines), %s and %s" % (a.out_md, text.count("\n"), a.out_csv, a.out_csv.replace("-cells-", "-keys-")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
