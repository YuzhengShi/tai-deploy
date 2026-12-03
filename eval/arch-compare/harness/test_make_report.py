"""Tests of make_report.py on a miniature analysis (no stack needed).

  cd eval/arch-compare/harness && python3 -B -m unittest test_make_report
"""
import csv
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_report as mr  # noqa: E402

REPORT = """arch-compare analysis (arch_analyze.py): MAIN ANALYSIS, rules applied
tag main, tier 1 | seed 20261201, bootstrap draws 10000 | records read 4, runs analysed (final attempts) 4
inputs: /home/someone/tai-arch/results/arch-main.jsonl
arch_analyze.py sha256 aaaa
scoring: arch_checks sha256 bbbb
prices h: input 0.15 per Mtoken (USD; source https://docs.z.ai/guides/overview/pricing; date 2026-12-03)

## 1. Cells and invalid runs (design 8.3; R1, R2)
cell  runs
A3 h  2

## 2. Validity
V1 ok

## 3. Quality by task type
T1  2/2

## Readings of the design used by this script
R1 something
"""


def cell(model, arch, outcomes, money=0.01, seconds=30.0):
    return {"model": model, "arch": arch, "label": "%s %s" % (arch, model), "n_runs": 2, "n_valid": 2, "n_invalid": 0, "invalid_share": 0.0, "clean": True,
            "counts": {"s1_intro": {"K_s1": outcomes}}, "quality": {"y": 1.0, "ylo": 0.5, "yhi": 1.0}, "v1": {"checks": {"F3": {"ok": True}}}, "v3": {"ok": True},
            "cost": {"med": {"money_total": money, "money_session": money / 2, "money_nocache": money * 2, "seconds": seconds}, "money_writer_median": 0.001, "seconds_mean": seconds + 1, "seconds_p90": seconds * 2,
                     "session_calls_mean": 1.5, "session_calls_median": 1, "writer_calls_mean": 1, "in_median": 1000, "in_mean": 1100, "uncached_median": 200, "out_median": 50, "out_mean": 55, "cached_share": 0.8},
            "tools": {"calls_per_turn": 0.5, "calls_per_run": {"mean": 1.0, "runs_with_zero": 1}}, "latency": {"segments": {"platform": {"p50": 5.0}, "model": {"p50": 20.0}, "tool": {"p50": 3.0}, "prefetch": {"p50": 0.0}}}}


class TestSections(unittest.TestCase):
    def setUp(self):
        self.lines = REPORT.split("\n")
        self.sec = mr.split_sections(self.lines)

    def test_sections_are_found_with_their_lines(self):
        self.assertEqual(set(self.sec), {"1", "2", "3", "readings"})
        a, b = self.sec["1"]
        self.assertEqual(self.lines[a - 1], "## 1. Cells and invalid runs (design 8.3; R1, R2)")
        self.assertEqual(self.lines[b - 1], "A3 h  2")                           # trailing blank lines are not part of the section
        self.assertEqual(self.sec["2"][0], b + 2)

    def test_tokens_become_the_lines_of_the_section(self):
        out = mr.expand_tokens("see {{L:2}} and {{L:9}}", self.sec)
        self.assertIn("`analysis/report.txt` lines %d-%d (section 2)" % self.sec["2"], out)
        self.assertIn("section 9: not in this analysis", out)

    def test_the_path_the_analysis_read_is_redacted_in_an_embedded_block(self):
        a, b = self.sec["1"]
        self.assertNotIn("someone", mr.block(self.lines, 1, 12))
        self.assertIn("redacted", mr.block(self.lines, 1, 12))
        self.assertIn("A3 h  2", mr.block(self.lines, a, b))

    def test_embed_names_its_source(self):
        text = mr.embed("Title", "3", self.lines, self.sec, comment="a comment")
        self.assertIn("### Title", text)
        self.assertIn("Source: `analysis/report.txt` lines", text)
        self.assertIn("a comment", text)
        self.assertIn("T1  2/2", text)
        self.assertIn("is not in this analysis", mr.embed("T", "99", self.lines, self.sec))


class TestClean(unittest.TestCase):
    def test_what_must_not_be_in_a_report_is_found(self):
        for bad in ("host 192.168.1.5 is", "key sk-abcdefghij", "ZAI_API_KEY=x", "/home/yuzheng/x", "the live service", "the live gateway", "\u7ebf\u4e0a\u7f51\u5173", "Nora", "C:\\\\Users", "127.0.0.1"):
            self.assertTrue(mr.check_clean(bad), bad)

    def test_ordinary_text_passes(self):
        self.assertEqual(mr.check_clean("A3 x B, 70 runs, money $0.02 per turn, p90 66.6 s, https://docs.z.ai/guides/overview/pricing, 2026-12-03, version 1.4.0"), [])
        self.assertEqual(mr.check_clean("deliver 5/5; the survival of the simpler design"), [])           # 'live' inside another word is not the other use of the plan

    def test_scrub_replaces_paths_inside_json(self):
        self.assertEqual(mr.scrub({"tree": "/home/someone/tai/x", "n": 3, "l": ["/mnt/c/Users/a/b", "plain"]}), {"tree": "<path>", "n": 3, "l": ["<path>", "plain"]})


class TestTables(unittest.TestCase):
    def setUp(self):
        self.analysis = {"cells": {"h|A1": cell("h", "A1", [5, 5, 0]), "bmax|A3": cell("bmax", "A3", [3, 5, 0], money=0.05, seconds=80.0), "b|A3": cell("b", "A3", [4, 5, 0], money=0.02, seconds=40.0)}}

    def test_cells_csv_has_one_row_per_cell_and_reads_the_analysis(self):
        rows = mr.cells_csv_rows(self.analysis)
        self.assertEqual([(r["model"], r["arch"]) for r in rows], [("b", "A3"), ("bmax", "A3"), ("h", "A1")])
        r = {(x["model"], x["arch"]): x for x in rows}
        self.assertEqual(r[("bmax", "A3")]["money_total_median"], 0.05)
        self.assertEqual(r[("b", "A3")]["seconds_p90"], 80.0)
        self.assertEqual(r[("h", "A1")]["platform_p50"], 5.0)
        self.assertTrue(r[("h", "A1")]["v1_ok"])
        self.assertEqual(list(rows[0]), mr.CSV_COLUMNS)

    def test_key_counts_in_long_form(self):
        rows = mr.key_counts_rows(self.analysis)
        self.assertEqual(len(rows), 3)
        self.assertIn({"model": "bmax", "arch": "A3", "scenario": "s1_intro", "outcome": "K_s1", "x": 3, "n": 5, "unscored": 0}, rows)

    def test_csv_writer_writes_blank_for_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.csv")
            mr.write_csv(p, [{"model": "h", "arch": None}], ["model", "arch"])
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), "model,arch\nh,\n")

    def test_the_best_version_table_compares_2b_with_a3_b_and_computes_the_thinking_from_the_records(self):
        def call(chars, out):
            return {"role": "session", "event": "ok", "reasoning_chars": chars, "out": out}
        records = [{"model_alias": m, "arch": "A3", "scenario": "s1_intro", "k": k, "tag": "main", "tier": 1, "attempt": 0, "invalid": None, "turns": [{"gateway_calls": [call(c, o)]}]}
                   for m, c, o in (("bmax", 8000, 2000), ("bmax", 10000, 2200), ("b", 0, 100), ("b", 100, 120)) for k in (1,)]
        records[1]["k"] = 2
        records[3]["k"] = 2
        text = mr.best_version_table(self.analysis, records)
        self.assertIn("| key outcome K_s1 | 4/5 | 3/5 | -1 |", text)
        self.assertIn("| money per turn, median, cache price ($) | 0.02000 | 0.05000 | 0.03000 |", text)
        self.assertIn("reasoning text per turn, median characters (computed here) | 50 | 9000 | 8950 |", text)
        self.assertIn("(the cell bmax|A3 or b|A3 is not in this analysis", mr.best_version_table({"cells": {}}, []))

    def test_final_valid_takes_the_highest_attempt_and_leaves_out_invalid_and_halted(self):
        recs = [{"model_alias": "b", "arch": "A3", "scenario": "s1", "k": 1, "tag": "main", "tier": 1, "attempt": 0, "invalid": "x"},
                {"model_alias": "b", "arch": "A3", "scenario": "s1", "k": 1, "tag": "main", "tier": 1, "attempt": 1, "invalid": None},
                {"model_alias": "b", "arch": "A3", "scenario": "s1", "k": 2, "tag": "main", "tier": 1, "attempt": 0, "halted": True, "invalid": "HALT"},
                {"model_alias": "b", "arch": "A3", "scenario": "s1", "k": 3, "tag": "main", "tier": 2, "attempt": 0, "invalid": None}]
        got = mr.final_valid(recs, 1)
        self.assertEqual([(r["k"], r["attempt"]) for r in got], [(1, 1)])


class TestMain(unittest.TestCase):
    def test_a_report_with_a_forbidden_pattern_is_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            adir = os.path.join(d, "analysis")
            os.makedirs(adir)
            with open(os.path.join(adir, "report.txt"), "w", encoding="utf-8") as f:
                f.write(REPORT.replace("A3 h  2", "A3 h  2 and the live gateway"))
            with open(os.path.join(adir, "analysis.json"), "w", encoding="utf-8") as f:
                json.dump({"cells": {}}, f)
            rec = os.path.join(d, "r.jsonl")
            open(rec, "w", encoding="utf-8").close()
            md, cs = os.path.join(d, "o.md"), os.path.join(d, "o-cells-1.csv")
            err = io.StringIO()
            old = sys.stderr
            sys.stderr = err
            try:
                code = mr.main(["--analysis-dir", d, "--records", rec, "--out-md", md, "--out-csv", cs])
            finally:
                sys.stderr = old
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(md))
            self.assertIn("FORBIDDEN", err.getvalue())

    def test_a_clean_report_is_written_with_its_provenance_and_tables(self):
        with tempfile.TemporaryDirectory() as d:
            adir = os.path.join(d, "analysis")
            os.makedirs(adir)
            with open(os.path.join(adir, "report.txt"), "w", encoding="utf-8") as f:
                f.write(REPORT)
            with open(os.path.join(adir, "analysis.json"), "w", encoding="utf-8") as f:
                json.dump({"cells": {"h|A1": cell("h", "A1", [5, 5, 0])}}, f)
            rec = os.path.join(d, "r.jsonl")
            with open(rec, "w", encoding="utf-8") as f:
                f.write(json.dumps({"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "tag": "main", "tier": 1}) + "\n")
            nar = os.path.join(d, "n.md")
            with open(nar, "w", encoding="utf-8") as f:
                f.write("## Summary\nthe table is in {{L:3}}\n")
            md, cs = os.path.join(d, "results-tier1-20261204.md"), os.path.join(d, "results-tier1-cells-20261204.csv")
            out = io.StringIO()
            old = sys.stdout
            sys.stdout = out
            try:
                code = mr.main(["--analysis-dir", d, "--records", rec, "--out-md", md, "--out-csv", cs, "--date", "20261204", "--narrative", nar])
            finally:
                sys.stdout = old
            self.assertEqual(code, 0)
            with open(md, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("## 0. Provenance", text)
            self.assertIn("1 run attempts", text)
            self.assertIn("the table is in `analysis/report.txt` lines", text)
            self.assertIn("## 4. The best version", text)
            self.assertIn("analysis-tier1-20261204/", text)
            self.assertEqual(mr.check_clean(text), [])
            with open(cs, encoding="utf-8") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 1)
            self.assertTrue(os.path.exists(os.path.join(d, "results-tier1-keys-20261204.csv")))

    def test_notes_go_beside_their_section_and_the_reconcile_note_before_the_reconciliations(self):
        with tempfile.TemporaryDirectory() as d:
            adir = os.path.join(d, "analysis")
            os.makedirs(adir)
            with open(os.path.join(adir, "report.txt"), "w", encoding="utf-8") as f:
                f.write(REPORT)
            with open(os.path.join(adir, "analysis.json"), "w", encoding="utf-8") as f:
                json.dump({"cells": {"h|A1": cell("h", "A1", [5, 5, 0])}}, f)
            rec = os.path.join(d, "r.jsonl")
            with open(rec, "w", encoding="utf-8") as f:
                f.write(json.dumps({"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "tag": "main", "tier": 1}) + "\n")
            n3, rn, rc = os.path.join(d, "n3.md"), os.path.join(d, "rn.md"), os.path.join(d, "reconcile-h.txt")
            for path, text in ((n3, "NOTE BESIDE THREE, see {{L:3}}\n"), (rn, "RECONCILE NOTE\n"), (rc, "model h: 1 call\n")):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            md, cs = os.path.join(d, "o.md"), os.path.join(d, "o-cells-1.csv")
            old = sys.stdout
            sys.stdout = io.StringIO()
            try:
                code = mr.main(["--analysis-dir", d, "--records", rec, "--out-md", md, "--out-csv", cs, "--note", "3=" + n3, "--reconcile-note", rn, "--reconcile", rc])
            finally:
                sys.stdout = old
            self.assertEqual(code, 0)
            with open(md, encoding="utf-8") as f:
                text = f.read()
            i_note, i_block = text.index("NOTE BESIDE THREE"), text.index("T1  2/2")
            self.assertLess(text.index("### 2.1"), i_note)
            self.assertLess(i_note, i_block)                           # the note comes before the embedded text of section 3, after its source line
            self.assertIn("`analysis/report.txt` lines", text[i_note:i_note + 120])    # the token inside the note is expanded
            self.assertLess(text.index("RECONCILE NOTE"), text.index("model h: 1 call"))
            self.assertIn("Not computed by a frozen script", text)      # section 4 says how the 2b table was made


if __name__ == "__main__":
    unittest.main()
