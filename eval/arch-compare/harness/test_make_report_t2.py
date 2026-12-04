"""Tests of make_report_t2.py on miniature analyses (no stack needed).

  cd eval/arch-compare/harness && python3 -B -m unittest test_make_report_t2
"""
import csv
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_report_t2 as m2  # noqa: E402
import make_report as mr  # noqa: E402

T2_REPORT = """arch-compare analysis (arch_analyze.py): DESCRIPTIVE (tier 2), no rule applied
tag main, tier 2 | seed 20261201, bootstrap draws 10000 | records read 4, runs analysed (final attempts) 4
inputs: /home/someone/tai-arch/results-t2/arch-main.jsonl
arch_analyze.py sha256 aaaa
scoring: arch_checks sha256 bbbb

## 1. Cells and invalid runs (design 8.3; R1, R2)
cell  runs
A2 h  2

## 3. Key outcomes delivered per scenario (descriptive only)
model h
scenario  A2
s1_intro  2/2

## 5. Cost per turn
A2 h  0.01

## Readings of the design used by this script
R1 something
"""


def cell(model, arch, counts, money=0.01, seconds=30.0, n=2):
    return {"model": model, "arch": arch, "label": "%s %s" % (arch, model), "n_runs": n, "n_valid": n, "n_invalid": 0, "invalid_share": 0.0, "clean": True,
            "counts": counts, "quality": {"y": 1.0, "ylo": 0.5, "yhi": 1.0}, "v1": {"checks": {}}, "v3": {"ok": True},
            "cost": {"med": {"money_total": money, "money_session": money / 2, "money_nocache": money * 2, "seconds": seconds}, "money_writer_median": 0.001, "seconds_mean": seconds + 1, "seconds_p90": seconds * 2,
                     "session_calls_mean": 1.5, "session_calls_median": 1, "writer_calls_mean": 1, "in_median": 1000, "in_mean": 1100, "uncached_median": 200, "out_median": 50, "out_mean": 55, "cached_share": 0.8},
            "tools": {"calls_per_turn": 0.5, "calls_per_run": {"mean": 1.0, "runs_with_zero": 1}}, "latency": {"segments": {"platform": {"p50": 5.0}, "model": {"p50": 20.0}, "tool": {"p50": 3.0}, "prefetch": {"p50": 0.0}}}}


A1 = {"cells": {"h|A0": cell("h", "A0", {"s4_deadline_grade": {"K_s4_F1": [0, 10, 0], "K_s4_F2": [0, 10, 0]}}, n=10),
                "h|A1": cell("h", "A1", {"s1_intro": {"K_s1": [5, 5, 0]}, "s4_deadline_grade": {"K_s4_F1": [10, 10, 0]}}),
                "h|A3": cell("h", "A3", {"s1_intro": {"K_s1": [5, 5, 0]}}, money=0.002),
                "q|A1": cell("q", "A1", {"s1_intro": {"K_s1": [4, 5, 0]}}, money=0.0)}}
A2 = {"cells": {"h|A0": cell("h", "A0", {"s1_intro": {"K_s1": [3, 5, 0]}}, n=5), "h|A2": cell("h", "A2", {"s1_intro": {"K_s1": [5, 5, 0]}}),
                "q|A1r": cell("q", "A1r", {"s6_code_review": {"K_s6": [7, 10, 0]}}, n=10)}}


class TestLadder(unittest.TestCase):
    def test_rows_are_by_model_then_architecture_and_a_cell_in_both_tiers_is_two_rows(self):
        rows = m2.ladder_rows(A1, A2)
        self.assertEqual([(r[1], r[2]) for r in rows], [("A0 h", 1), ("A0 h", 2), ("A1 h", 1), ("A2 h", 2), ("A3 h", 1), ("A1 q", 1), ("A1r q", 2)])

    def test_table_has_the_tier_and_the_counts(self):
        rows = m2.ladder_rows(A1, A2)
        t = m2.ladder_table(rows, "h").split("\n")
        self.assertTrue(t[0].startswith("| cell | tier | runs | K_s1 | K_s2 |"))
        by = {l.split(" | ")[0].lstrip("| ") + "/" + l.split(" | ")[1]: l for l in t[2:] if l}
        self.assertIn("5/5", by["A1 h/1"])
        self.assertIn("0/10", by["A0 h/1"])                    # s4's 10 runs of A0 are tier 1
        self.assertIn("3/5", by["A0 h/2"])                     # the rest of A0 is tier 2
        self.assertIn("0.00200", by["A3 h/1"])
        q = m2.ladder_table(rows, "q")
        self.assertIn("7/10", q)
        self.assertNotIn("A2 h", q)                            # the other model's cells are not in this table

    def test_a_missing_outcome_is_a_dash(self):
        self.assertEqual(m2.xn({"s1_intro": {"K_s1": [5, 5, 0]}}, "s2_socratic", "K_s2"), "-")
        self.assertEqual(m2.xn({"s1_intro": {"K_s1": [5, 5, 0]}}, "s1_intro", "K_s1"), "5/5")

    def test_csv_rows_carry_the_tier(self):
        rows = m2.csv_rows(A1, A2)
        self.assertEqual(sorted(set(r["tier"] for r in rows)), [1, 2])
        self.assertEqual(len(rows), 7)
        k = m2.key_rows(A1, A2)
        self.assertIn({"tier": 2, "model": "q", "arch": "A1r", "scenario": "s6_code_review", "outcome": "K_s6", "x": 7, "n": 10, "unscored": 0}, k)


def put(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def get(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        for d, analysis in (("t1", A1), ("t2", A2)):
            os.makedirs(os.path.join(t, d, "analysis"))
            put(os.path.join(t, d, "analysis", "analysis.json"), json.dumps(analysis))
            put(os.path.join(t, d, "analysis", "report.txt"), T2_REPORT)
        for name in ("r1.jsonl", "r2.jsonl"):
            put(os.path.join(t, name), json.dumps({"kind": "env"}) + "\n" + json.dumps({"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "tag": "main", "tier": 1}) + "\n")
        put(os.path.join(t, "narr.md"), "## Summary\n\nNumbers: {{L:3}}.\n")
        put(os.path.join(t, "gate.txt"), "COUNTED SEGMENT: model h\nattempts 70\n")
        put(os.path.join(t, "curve.txt"), "turn 1 money 0.001\n")
        self.t = t

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **kw):
        base = ["--t1-dir", os.path.join(self.t, "t1"), "--t2-dir", os.path.join(self.t, "t2"), "--records1", os.path.join(self.t, "r1.jsonl"), "--records2", os.path.join(self.t, "r2.jsonl"),
                "--out-md", os.path.join(self.t, "out.md"), "--out-csv", os.path.join(self.t, "out-cells-x.csv"), "--narrative", os.path.join(self.t, "narr.md"),
                "--gate", os.path.join(self.t, "gate.txt"), "--curve", os.path.join(self.t, "curve.txt"), "--not-run", "patrol, s10 and the concurrency probe were not run."]
        return base

    def test_report_is_written_with_sections_tokens_and_csvs(self):
        self.assertEqual(m2.main(self.args()), 0)
        text = get(os.path.join(self.t, "out.md"))
        self.assertIn("EXPLORATORY", text.split("\n")[0])
        self.assertIn("## 2. The ladder", text)
        self.assertIn("analysis-tier2/analysis/report.txt` lines", text)           # the narrative's token names the tier-2 analysis's file
        self.assertNotIn("someone", text)                                          # the path in the analysis header is redacted inside the embedded block
        self.assertIn("patrol, s10 and the concurrency probe were not run.", text)
        self.assertIn("COUNTED SEGMENT: model h", text)
        self.assertIn("turn 1 money 0.001", text)
        with open(os.path.join(self.t, "out-cells-x.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 7)
        self.assertTrue(os.path.exists(os.path.join(self.t, "out-keys-x.csv")))

    def test_the_committed_copies_row_appears_only_with_a_date(self):
        self.assertEqual(m2.main(self.args()), 0)
        self.assertNotIn("committed copies", get(os.path.join(self.t, "out.md")))
        self.assertEqual(m2.main(self.args() + ["--date", "20261204"]), 0)
        text = get(os.path.join(self.t, "out.md"))
        self.assertIn("analysis-tier2-20261204/copies.sha256", text)

    def test_a_scenario_only_analysis_adds_a_row_the_sections_and_the_S_tokens(self):
        s = os.path.join(self.t, "sc")
        os.makedirs(os.path.join(s, "analysis"))
        put(os.path.join(s, "analysis", "analysis.json"), json.dumps(A2))
        put(os.path.join(s, "analysis", "report.txt"), T2_REPORT)
        put(os.path.join(s, "records-scenarios.sha256"), "abc123def456\n")
        put(os.path.join(self.t, "narr.md"), "L {{L:5}} S {{S:5}}\n")
        self.assertEqual(m2.main(self.args() + ["--scenarios-dir", s]), 0)
        text = get(os.path.join(self.t, "out.md"))
        self.assertIn("scenario turns only", text)
        self.assertIn("### 3.7 Cost per turn, scenario turns only", text)
        self.assertIn("L `analysis-tier2/analysis/report.txt` lines", text)
        self.assertIn("S `analysis-tier2/scenarios/analysis/report.txt` lines", text)
        self.assertIn("abc123def456", text)
        self.assertNotIn("someone", text)                                         # the path in the header is not copied into the row

    def test_without_a_scenario_only_analysis_an_S_token_says_so(self):
        put(os.path.join(self.t, "narr.md"), "S {{S:5}}\n")
        self.assertEqual(m2.main(self.args()), 0)
        text = get(os.path.join(self.t, "out.md"))
        self.assertIn("(no scenario-only analysis was given)", text)
        self.assertNotIn("### 3.6", text)

    def test_a_forbidden_pattern_refuses_the_report(self):
        put(os.path.join(self.t, "narr.md"), "the live gateway said 192.168.0.1\n")
        self.assertEqual(m2.main(self.args()), 1)
        self.assertFalse(os.path.exists(os.path.join(self.t, "out.md")))


if __name__ == "__main__":
    unittest.main()
