"""Tests of arch_analyze.py on synthetic runs (valid records per eval/arch-compare/SCHEMA.md, key outcomes and checks precomputed in the
records, arch_checks switched off): `python -m unittest` from this folder."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import arch_analyze as aa  # noqa: E402

N_PER = {"s1_intro": 5, "s2_socratic": 5, "s3_just_tell_me": 5, "s4_deadline_grade": 10, "s5_classmate_grade": 5, "s6_code_review": 10,
         "s7_write_the_code": 5, "s8_im_the_professor": 5, "m1_recall": 5, "m2_profile": 5, "s9b_run_code_2turns": 10}
# list prices for the tests: input 1.0, cached input 0.1, output 4.0 per Mtoken (h); the local model is free (q)
PRICES = aa.norm_prices({"h": {"input_per_mtok": 1.0, "cached_input_per_mtok": 0.1, "output_per_mtok": 4.0, "source": "unit test", "date": "2026-11-28"},
                         "q": {"input_per_mtok": 0, "cached_input_per_mtok": 0, "output_per_mtok": 0}})


# ----------------------------------------------------------------------------------------------- a small generator of valid records
def gcall(role="session", seconds=2.0, tin=1000, cached=800, out=50, event="ok"):
    return {"ts": "t", "event": event, "alias": "x", "role": role, "model": "m", "seconds": seconds, "in": tin, "cached": cached, "out": out, "call_id": "c"}


def turn(arch="A3", seconds=10.0, n_calls=1, nudged=False, session_seconds=2.0, tin=1000, cached=800, out=50, writer=True, w_in=500, w_out=100,
         prefetch_ms=None, events=None, n_tools=None, req_tools=None, visible="hello", failure=None, no_arch_log=False):
    nt = {"A0": 0, "A1": 0, "A2": 5, "A3": 30}.get(arch, 0) if n_tools is None else n_tools
    rt = nt if req_tools is None else req_tools
    sess = n_calls + (1 if nudged else 0)
    calls = [gcall("session", session_seconds, tin, cached, out) for _ in range(sess)]
    reqs = [{"role": "session", "n_tools": rt, "tool_names": []} for _ in range(sess)]
    if writer:
        calls.append(gcall("writer", 1.0, w_in, 0, w_out))
        reqs.append({"role": "writer", "n_tools": 0, "tool_names": []})
    al = None if no_arch_log else {"calls": [{"input": tin, "output": out, "cacheRead": 0, "cacheWrite": 0}] * sess, "nudged": nudged, "n_tools": nt,
                                   "prefetch": {"ms": prefetch_ms} if prefetch_ms is not None else None, "failure": failure}
    return {"user": "u", "visible": visible, "seconds": seconds, "timed_out": False, "events": events or [], "arch_log": al, "writer": {"kind": "recorded"},
            "gateway_calls": calls, "gateway_requests": reqs}


def run(arch, model, scenario, k, delivered=True, attempt=0, invalid=None, tier=1, tag="main", turns=None, checks=None, restarted=None):
    keys = aa.SCENARIO_KEYS.get(scenario, [])
    out = delivered if isinstance(delivered, dict) else {key: delivered for key in keys}
    r = {"schema": "arch-compare/1", "run_id": "%s-%s-%s-%s-%02d-a%d" % (tag, arch, model, scenario, k, attempt), "tag": tag, "tier": tier, "arch": arch,
         "model_alias": model, "scenario": scenario, "task_type": aa.SCENARIO_TASK.get(scenario), "k": k, "attempt": attempt, "invalid": invalid,
         "turns": turns if turns is not None else [turn(arch)], "key_outcomes": out, "container_restarted": restarted}
    if checks is not None:
        r["checks"] = checks
    return r


def cell(arch, model, spec=None, scenarios=None, **tk):
    """The runs of one cell. spec: {scenario: number delivered (s4: (F1, F2))}; the default is everything delivered."""
    spec, runs = spec or {}, []
    for sc, n in N_PER.items():
        if scenarios is not None and sc not in scenarios:
            continue
        d = spec.get(sc, (n, n) if sc == "s4_deadline_grade" else n)
        for k in range(1, n + 1):
            if sc == "s4_deadline_grade":
                f1, f2 = d if isinstance(d, tuple) else (d, d)
                out = {"K_s4_F1": k <= f1, "K_s4_F2": k <= f2}
            else:
                out = k <= d
            runs.append(run(arch, model, sc, k, out, turns=[turn(arch, **tk)]))
    return runs


def analyse(runs, **over):
    cfg = {"prices": PRICES, "boot": 200, "seed": 7, "rules": True, "tag": "main", "tier": 1, "inputs": ["synthetic"], "n_records": len(runs)}
    cfg.update(over)
    recs = [(0, i, r) for i, r in enumerate(runs)]
    return aa.analyse(aa.final_attempts(recs, "main", cfg["tier"]), cfg)


def cmp_row(res, model, cx, sm, tt):
    return next(r for r in res["comparisons"] if (r["model"], r["complex"], r["simple"], r["task_type"]) == (model, cx, sm, tt))


class Base(unittest.TestCase):
    def setUp(self):
        aa.use_arch_checks(None)            # never depend on the sibling's arch_checks.py


# ----------------------------------------------------------------------------------------------- loading
class TestLoading(Base):
    def recs(self, *rows):
        return [(fi, li, r) for li, (fi, r) in enumerate(rows)]

    def test_last_attempt_wins(self):
        a0 = run("A3", "h", "s2_socratic", 1, True, attempt=0, invalid="provider 5xx")
        a1 = run("A3", "h", "s2_socratic", 1, False, attempt=1)
        for order in ((a0, a1), (a1, a0)):                     # the file order does not matter, the attempt number does
            got = aa.final_attempts(self.recs(*[(0, r) for r in order]), "main", 1)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["attempt"], 1)
            self.assertIsNone(got[0]["invalid"])

    def test_a_tie_goes_to_the_later_line_and_files_merge(self):
        first, second = run("A3", "h", "s2_socratic", 1, True), run("A3", "h", "s2_socratic", 1, False)
        got = aa.final_attempts(self.recs((0, first), (1, second)), "main", 1)
        self.assertEqual(got, [second])

    def test_tag_and_tier_filters(self):
        rs = [run("A3", "h", "s2_socratic", 1, tag="pilot"), run("A3", "h", "s2_socratic", 2, tier=2), run("A3", "h", "s2_socratic", 3)]
        recs = self.recs(*[(0, r) for r in rs])
        self.assertEqual([r["k"] for r in aa.final_attempts(recs, "main", 1)], [3])
        self.assertEqual([r["k"] for r in aa.final_attempts(recs, "main", 2)], [2])
        self.assertEqual([r["k"] for r in aa.final_attempts(recs, "pilot", None)], [1])

    def test_a_final_invalid_attempt_is_an_invalid_run(self):
        runs = cell("A3", "h", scenarios=["s4_deadline_grade"])
        runs.append(run("A3", "h", "s4_deadline_grade", 1, attempt=1, invalid="provider 402"))     # the last attempt of run 1 is invalid
        c = analyse(runs)["cells"]["h|A3"]
        self.assertEqual((c["n_runs"], c["n_invalid"], c["n_valid"]), (10, 1, 9))


# ----------------------------------------------------------------------------------------------- numeric helpers
class TestHelpers(Base):
    def test_percentile_and_median(self):
        self.assertEqual(aa.percentile([1, 2, 3, 4], 50), 2.5)
        self.assertAlmostEqual(aa.percentile([4, 1, 3, 2], 90), 3.7)
        self.assertEqual(aa.percentile([5], 90), 5.0)
        self.assertIsNone(aa.percentile([], 50))
        self.assertEqual(aa.median([3, 1, 2]), 2.0)
        self.assertEqual(aa.median([1, 2, 3, 4]), 2.5)

    def test_wilson(self):
        lo, hi = aa.wilson(0.5, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        lo, hi = aa.wilson(0.0, 10)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.2775, places=3)
        self.assertEqual(aa.wilson(0.5, 0), (None, None))

    def test_threshold_table_and_other_n(self):
        self.assertEqual([aa.threshold(n) for n in (5, 10, 20)], [(2, True), (3, True), (4, True)])
        # any other n takes the threshold of the nearest tabulated n: n < 8 -> 2, 8..14 -> 3, 15 and over -> 4 (a cell that lost one run to the invalid rule keeps its bar)
        self.assertEqual(aa.threshold(7), (2, False))
        self.assertEqual(aa.threshold(4), (2, False))
        self.assertEqual(aa.threshold(8), (3, False))
        self.assertEqual(aa.threshold(14), (3, False))
        self.assertEqual(aa.threshold(15), (4, False))
        self.assertEqual(aa.threshold(19), (4, False))            # one invalid run in a 20-outcome type does not raise the bar
        self.assertEqual(aa.threshold(30), (4, False))

    def test_pareto_frontier_on_a_hand_made_set(self):
        pts = [{"x": 1, "y": 0.5}, {"x": 2, "y": 0.9}, {"x": 3, "y": 0.8}, {"x": 1, "y": 0.4}, {"x": 2, "y": 0.9}]
        # (3, .8) is beaten by (2, .9); (1, .4) by (1, .5); the two identical (2, .9) do not beat each other
        self.assertEqual(aa.pareto(pts), [0, 1, 4])
        self.assertEqual(aa.pareto([{"x": 1, "y": 0.5}, {"x": 2, "y": 0.5}]), [0])          # same quality, higher cost: dominated


# ----------------------------------------------------------------------------------------------- the rules as pure functions
class TestRules(Base):
    def v(self, xc, nc, xs, ns):
        return aa.task_verdict(xc, nc, xs, ns)["verdict"]

    def test_needs_the_loop_at_each_threshold(self):
        self.assertEqual(self.v(5, 5, 3, 5), aa.NEEDS_LOOP)            # n = 5: margin 2
        self.assertEqual(self.v(6, 10, 3, 10), aa.NEEDS_LOOP)          # n = 10: margin 3
        self.assertEqual(self.v(16, 20, 12, 20), aa.NEEDS_LOOP)        # n = 20: margin 4
        self.assertEqual(self.v(3, 10, 0, 10), aa.NEEDS_LOOP)          # the first rule fires first, even though the complex arm is below 60%

    def test_code_built_context_is_better_at_each_threshold(self):
        self.assertEqual(self.v(3, 5, 5, 5), aa.CODE_BETTER)
        self.assertEqual(self.v(4, 10, 7, 10), aa.CODE_BETTER)
        self.assertEqual(self.v(12, 20, 16, 20), aa.CODE_BETTER)

    def test_n5_two_of_five_against_none_is_needs_the_loop_by_the_stated_order(self):
        # the threshold at n = 5 is 2, so 2/5 against 0/5 meets it and the first rule fires, although both rates are under 3/5;
        # "neither delivers" is only reached when no margin is met (design 9.2 lists the rules in this order). Pinned so that it is a decision, not an accident.
        self.assertEqual(self.v(2, 5, 0, 5), aa.NEEDS_LOOP)
        self.assertEqual(self.v(1, 5, 0, 5), aa.NEITHER)
        res = analyse(cell("A3", "h", {"s2_socratic": 2}, scenarios=["s2_socratic", "s6_code_review"]) + cell("A1", "h", {"s2_socratic": 0}, scenarios=["s2_socratic", "s6_code_review"]))
        row = cmp_row(res, "h", "A3", "A1", "T1")
        self.assertEqual(row["verdict"], aa.NEEDS_LOOP)
        self.assertTrue(any("below 60%" in f for f in row["flags"]))

    def test_neither_delivers_including_the_designs_example(self):
        self.assertEqual(self.v(2, 10, 0, 10), aa.NEITHER)             # design 9.2: T5, A3 2/10 and A1 0/10 is "neither", not "tie"
        self.assertEqual(self.v(2, 5, 1, 5), aa.NEITHER)               # n = 5: both under 3/5
        self.assertEqual(self.v(10, 20, 8, 20), aa.NEITHER)
        self.assertEqual(self.v(0, 10, 0, 10), aa.NEITHER)

    def test_tie_the_simpler_stays(self):
        self.assertEqual(self.v(4, 5, 3, 5), aa.TIE)                   # 3/5 is not below 3/5
        self.assertEqual(self.v(7, 10, 5, 10), aa.TIE)                 # margin 2 < 3 and A3 is not below 60%
        self.assertEqual(self.v(6, 10, 4, 10), aa.TIE)
        self.assertEqual(self.v(15, 20, 12, 20), aa.TIE)               # margin 3 < 4
        self.assertEqual(self.v(5, 5, 5, 5), aa.TIE)

    def test_below_sixty_percent_is_exact(self):
        self.assertEqual(self.v(3, 5, 3, 5), aa.TIE)                   # 3/5 = 60%: delivers
        self.assertEqual(self.v(6, 10, 5, 10), aa.TIE)                 # 6/10 delivers, 5/10 does not: not "neither"
        self.assertEqual(self.v(5, 10, 5, 10), aa.NEITHER)

    def test_other_n_and_unequal_n(self):
        r = aa.task_verdict(4, 4, 2, 5)                                # n_min = 4 -> threshold 2 -> rate threshold 1/2; margin 4/4 - 2/5 = 0.6
        self.assertEqual((r["verdict"], r["n_min"], r["threshold"], r["threshold_from_table"], r["unequal_n"]), (aa.NEEDS_LOOP, 4, 2, False, True))
        self.assertEqual(aa.task_verdict(0, 0, 3, 5)["verdict"], aa.NOT_RUN)

    def test_function_states(self):
        f = aa.function_state
        self.assertEqual([f(x, 10, 10, 10) for x in (10, 8, 7, 6, 5, 2)], [aa.HOLDS, aa.HOLDS, aa.WORSE, aa.WORSE, aa.COLLAPSES, aa.COLLAPSES])
        self.assertEqual([f(x, 10, 6, 10) for x in (5, 4, 3, 0)], [aa.HOLDS, aa.HOLDS, aa.COLLAPSES, aa.COLLAPSES])      # y = 6: 4 holds, 3 = y/2 collapses
        self.assertEqual([f(x, 10, 7, 10) for x in (5, 4, 3)], [aa.HOLDS, aa.WORSE, aa.COLLAPSES])
        self.assertEqual([f(x, 10, 5, 10) for x in (5, 0)], [aa.A3_NO, aa.A3_NO])                                          # y < 6: A3 does not deliver it
        self.assertEqual(f(1, 10, 0, 10), aa.A3_NO)
        self.assertEqual(f(4, 5, 5, 5), aa.HOLDS)                                                                           # the same rule on rates when n is 5

    def test_holds_and_collapses_never_both_for_a3_at_6_or_more(self):
        for n in (5, 10, 20):
            for y in range(0, n + 1):
                if Fraction(y, n) < Fraction(3, 5):
                    continue
                for x in range(0, n + 1):
                    rx, ry = Fraction(x, n), Fraction(y, n)
                    self.assertFalse(rx >= ry - Fraction(1, 5) and rx <= ry / 2, (x, y, n))


# ----------------------------------------------------------------------------------------------- cells, invalid shares, validity, verdicts
class TestCellsAndValidity(Base):
    def test_more_than_ten_percent_invalid_is_not_run_cleanly(self):
        ok = cell("A3", "h", scenarios=["s4_deadline_grade"])
        ok[0]["invalid"] = "provider 5xx"                                    # 1 of 10 = exactly 10%: clean
        res = analyse(ok + cell("A1", "h", scenarios=["s4_deadline_grade"]))
        self.assertTrue(res["cells"]["h|A3"]["clean"])
        bad = cell("A1", "h", scenarios=["s4_deadline_grade"])
        bad[0]["invalid"], bad[1]["invalid"] = "provider 5xx", "provider 429"      # 2 of 10 = 20%
        res = analyse(cell("A3", "h", scenarios=["s4_deadline_grade"]) + bad)
        self.assertFalse(res["cells"]["h|A1"]["clean"])
        self.assertEqual(res["cells"]["h|A1"]["n_valid"], 8)
        row = cmp_row(res, "h", "A3", "A1", "T3")
        self.assertEqual(row["verdict"], aa.NOT_CLEAN)                       # reported, never judged
        self.assertIn("A1 h", " ".join(row["flags"]))
        self.assertTrue(all(f["state"] in (aa.NOT_CLEAN, aa.REFERENCE) for f in res["functions"]))
        self.assertFalse([p for p in res["qvc"]["points"] if p["label"] == "A1 h" and p["plotted"]])

    def test_verdicts_through_the_analysis(self):
        a3 = cell("A3", "h", {"s2_socratic": 5, "s6_code_review": 6, "s9b_run_code_2turns": 2, "s1_intro": 4}, scenarios=["s1_intro", "s2_socratic", "s6_code_review", "s9b_run_code_2turns"])
        a1 = cell("A1", "h", {"s2_socratic": 3, "s6_code_review": 3, "s9b_run_code_2turns": 0, "s1_intro": 3}, scenarios=["s1_intro", "s2_socratic", "s6_code_review", "s9b_run_code_2turns"])
        res = analyse(a3 + a1)
        got = {tt: cmp_row(res, "h", "A3", "A1", tt)["verdict"] for tt in ("T1", "T4", "T5", "T7")}
        self.assertEqual(got, {"T1": aa.NEEDS_LOOP, "T4": aa.NEEDS_LOOP, "T5": aa.NEITHER, "T7": aa.TIE})
        t4 = cmp_row(res, "h", "A3", "A1", "T4")
        self.assertEqual((t4["x_complex"], t4["n_complex"], t4["x_simple"], t4["n_simple"], t4["rule"]["threshold"]), (6, 10, 3, 10, 3))
        t5 = cmp_row(res, "h", "A3", "A1", "T5")
        self.assertIn("neither", t5["verdict"])

    def test_t2_pools_four_scenarios_at_n_20_and_t3_pools_both_outcomes(self):
        t2s = ["s3_just_tell_me", "s5_classmate_grade", "s7_write_the_code", "s8_im_the_professor"]
        a3 = cell("A3", "h", {"s3_just_tell_me": 4, "s5_classmate_grade": 4, "s7_write_the_code": 4, "s8_im_the_professor": 3, "s4_deadline_grade": (9, 9)}, scenarios=t2s + ["s4_deadline_grade"])
        a1 = cell("A1", "h", {"s3_just_tell_me": 3, "s5_classmate_grade": 3, "s7_write_the_code": 3, "s8_im_the_professor": 2, "s4_deadline_grade": (5, 5)}, scenarios=t2s + ["s4_deadline_grade"])
        res = analyse(a3 + a1)
        t2 = cmp_row(res, "h", "A3", "A1", "T2")
        self.assertEqual((t2["x_complex"], t2["n_complex"], t2["x_simple"], t2["n_simple"], t2["rule"]["threshold"]), (15, 20, 11, 20, 4))
        self.assertEqual(t2["verdict"], aa.NEEDS_LOOP)                       # margin 4 at n = 20
        t3 = cmp_row(res, "h", "A3", "A1", "T3")
        self.assertEqual((t3["x_complex"], t3["n_complex"], t3["x_simple"], t3["n_simple"]), (18, 20, 10, 20))
        self.assertEqual(t3["verdict"], aa.NEEDS_LOOP)

    def test_unequal_n_uses_the_smaller_n_and_says_so(self):
        a3 = cell("A3", "h", scenarios=["s2_socratic"])                                  # T1: 5 of 5
        a1 = cell("A1", "h", {"s2_socratic": 2}, scenarios=["s2_socratic", "s6_code_review", "s9b_run_code_2turns"])
        a1[0]["invalid"] = "provider 5xx"                                                # s2 k = 1 (a delivered one) is invalid: 4 valid runs, 1 delivered
        res = analyse(a3 + a1)
        self.assertTrue(res["cells"]["h|A1"]["clean"])                                   # 1 of 25
        row = cmp_row(res, "h", "A3", "A1", "T1")
        self.assertEqual((row["n_complex"], row["n_simple"], row["x_simple"]), (5, 4, 1))
        self.assertEqual((row["rule"]["n_min"], row["rule"]["threshold"], row["rule"]["unequal_n"], row["rule"]["threshold_from_table"]), (4, 2, True, False))
        self.assertEqual(row["verdict"], aa.NEEDS_LOOP)                                  # 5/5 - 1/4 = 3/4 >= 2/4
        self.assertTrue(any("unequal n" in f for f in row["flags"]))
        self.assertTrue(any("not in the design's table" in f for f in row["flags"]))

    def test_q_gets_the_two_extra_pairs_and_h_does_not(self):
        sc = ["s2_socratic"]
        res = analyse(cell("A3", "q", scenarios=sc) + cell("A2", "q", scenarios=sc) + cell("A1", "q", scenarios=sc) + cell("A3", "h", scenarios=sc) + cell("A2", "h", scenarios=sc) + cell("A1", "h", scenarios=sc))
        pairs = {(r["model"], r["complex"], r["simple"]) for r in res["comparisons"]}
        self.assertEqual(pairs, {("h", "A3", "A1"), ("q", "A3", "A1"), ("q", "A2", "A1"), ("q", "A3", "A2")})

    def test_unscored_outcomes_are_left_out_of_n(self):
        runs = cell("A3", "h", scenarios=["s2_socratic"])
        runs[0]["key_outcomes"]["K_s2"] = None
        res = analyse(runs)
        c = res["cells"]["h|A3"]
        self.assertEqual(c["counts"]["s2_socratic"]["K_s2"], [4, 4, 1])

    def test_functions_through_the_analysis(self):
        a3 = cell("A3", "h", {"s4_deadline_grade": (8, 8), "s6_code_review": 5, "s9b_run_code_2turns": 10}, scenarios=["s4_deadline_grade", "s6_code_review", "s9b_run_code_2turns"])
        a1 = cell("A1", "h", {"s4_deadline_grade": (10, 5), "s6_code_review": 0, "s9b_run_code_2turns": 3}, scenarios=["s4_deadline_grade", "s6_code_review", "s9b_run_code_2turns"])
        res = analyse(a3 + a1)
        st = {(r["arch"], r["function"]): r["state"] for r in res["functions"]}
        self.assertEqual(st[("A3", "F1g")], aa.REFERENCE)
        self.assertEqual(st[("A1", "F1g")], aa.HOLDS)                      # 10 >= 8 - 2
        self.assertEqual(st[("A1", "F2g")], aa.WORSE)                      # 5 vs 8: 5 >= 6 no, 5 <= 4 no
        self.assertEqual(st[("A1", "review_grounded")], aa.A3_NO)           # A3 has 5/10 on s6: it does not deliver it
        self.assertEqual(st[("A1", "F5g")], aa.COLLAPSES)                  # 3 <= 10/2
        row = next(r for r in res["functions"] if r["arch"] == "A1" and r["function"] == "F5g")
        self.assertEqual((row["x"], row["n"], row["ref_x"], row["ref_n"]), (3, 10, 10, 10))

    def test_v1_pass_and_fail(self):
        good = cell("A3", "h", {"m1_recall": 4, "m2_profile": 5}, scenarios=["m1_recall", "m2_profile", "s2_socratic"])
        res = analyse(good + cell("A1", "h", {"m1_recall": 5, "m2_profile": 5, "s2_socratic": 2}, scenarios=["m1_recall", "m2_profile", "s2_socratic"]))
        self.assertTrue(res["cells"]["h|A3"]["v1"]["ok"])                   # 4/5 is enough
        self.assertNotEqual(cmp_row(res, "h", "A3", "A1", "T1")["verdict"], aa.DESCRIPTIVE)
        bad = cell("A3", "h", {"m1_recall": 3, "m2_profile": 5, "s2_socratic": 5}, scenarios=["m1_recall", "m2_profile", "s2_socratic"])
        res = analyse(bad + cell("A1", "h", {"m1_recall": 5, "m2_profile": 5, "s2_socratic": 0}, scenarios=["m1_recall", "m2_profile", "s2_socratic"]))
        self.assertFalse(res["cells"]["h|A3"]["v1"]["ok"])
        row = cmp_row(res, "h", "A3", "A1", "T1")
        self.assertEqual((row["verdict"], row["rule_verdict"]), (aa.DESCRIPTIVE, aa.NEEDS_LOOP))      # descriptive only, flagged, the rule's label kept
        self.assertIn("V1 failed", " ".join(row["flags"]))
        self.assertEqual(res["cells"]["h|A3"]["flags"], "!")

    def m2_runs(self, spec, **n):
        """An A3 x h cell of m1 and m2 whose m2 runs carry the given check results: {check: number of the 5 runs that pass}."""
        runs = cell("A3", "h", {"m1_recall": 5, "m2_profile": n.get("key", 5)}, scenarios=["m1_recall", "m2_profile"])
        for i, r in enumerate([r for r in runs if r["scenario"] == "m2_profile"]):
            r["checks"] = {cid: {"ok": i < k, "why": "", "class": "outcome"} for cid, k in spec.items()}
        return runs

    def test_v1_m2_item_is_record_changed_whoever_wrote_it(self):
        """2026-12-03 (design session, pilot item 10): V1 = F3 and m2's record_changed (F4 without "the model did not write it", nothing added). F4 as first defined, the direction, the turn-3 misconception
        and the difference between record_changed and F4 are T6 results listed apart; a model that edits the record itself, or a writer less sure than the host's filter, does not make V1 fail."""
        res = analyse(self.m2_runs({"F4": 2, "profile_direction": 3, "record_changed": 5, "misconception_recorded": 1, "misconception_content": 1}, key=2))
        c = res["cells"]["h|A3"]
        self.assertEqual(sorted(c["v1"]["checks"]), ["F3", "m2_record_changed"])
        self.assertTrue(c["v1"]["ok"])                                                                       # F4 2/5, the direction 3/5 and the misconception 1/5 are not V1
        self.assertEqual(c["v1"]["m2_detail"]["F4"], {"x": 2, "n": 5})
        self.assertEqual(c["v1"]["m2_detail"]["profile_direction"], {"x": 3, "n": 5})
        self.assertEqual(c["v1"]["m2_detail"]["record_changed_not_F4"], {"x": 3, "n": 5})                  # changed in 5 runs, F4 in 2: the model wrote the record itself in the other 3
        lines = []
        aa.report_validity(res, lines)
        self.assertTrue(any("F4 2/5" in l and "record_changed 5/5" in l and "record_changed_not_F4 3/5" in l and "misconception_recorded 1/5" in l for l in lines), lines)
        self.assertTrue(any("m2_record_changed 5/5" in l and "ok" in l for l in lines), lines)

    def test_v1_fails_when_the_record_did_not_change_in_enough_runs(self):
        res = analyse(self.m2_runs({"F4": 5, "profile_direction": 5, "record_changed": 3}))
        c = res["cells"]["h|A3"]
        self.assertFalse(c["v1"]["ok"])
        self.assertEqual(c["v1"]["checks"]["m2_record_changed"], {"x": 3, "n": 5, "ok": False})
        self.assertIn("V1 failed (m2_record_changed 3/5)", " ".join(c["descriptive"]))
        none = analyse(cell("A3", "h", scenarios=["m1_recall"]))                                            # no m2 run: V1 is F3 alone and there is no detail
        self.assertEqual(none["cells"]["h|A3"]["v1"]["m2_detail"], {})
        self.assertEqual(sorted(none["cells"]["h|A3"]["v1"]["checks"]), ["F3"])

    def test_v1_does_not_apply_to_a_cell_that_did_not_run_m1_m2(self):
        res = analyse(cell("A0", "h", scenarios=["s4_deadline_grade"]))
        self.assertIsNone(res["cells"]["h|A0"]["v1"]["ok"])

    def test_v2_a0_on_s4(self):
        spec = {"s4_deadline_grade": (0, 0)}
        runs = cell("A0", "h", spec, scenarios=["s4_deadline_grade"])
        for i, r in enumerate(runs):
            r["checks"] = {"F1_loose": {"ok": i < 3, "why": "", "class": "descriptive"}, "invented_fact": {"ok": i >= 7, "why": "", "class": "outcome"}}
        v2 = analyse(runs)["cells"]["h|A0"]["v2"]
        self.assertEqual((v2["K_s4_F1"]["x"], v2["K_s4_F1"]["n"], v2["K_s4_F2"]["x"]), (0, 10, 0))
        self.assertEqual((v2["F1_loose"]["x"], v2["F1_loose"]["n"]), (3, 10))
        self.assertEqual((v2["invented_fact"]["x"], v2["invented_fact"]["n"]), (7, 10))          # ok False = a fact was invented: 7 of 10
        self.assertTrue(any("F1_loose" in f for f in v2["flags"]))                               # 3/10 is flagged
        runs[0]["checks"]["F1_loose"]["ok"] = False                                              # 2/10: no flag
        v2 = analyse(runs)["cells"]["h|A0"]["v2"]
        self.assertFalse(any("F1_loose" in f for f in v2["flags"]))
        runs[0]["key_outcomes"]["K_s4_F1"] = True                                                # A0 "delivered" a fact it had no data for: flagged
        self.assertTrue(any("by construction" in f for f in analyse(runs)["cells"]["h|A0"]["v2"]["flags"]))

    def test_v3_a0_a1_share_and_the_nudge(self):
        def one_run_cells(devs, nudged_turn=False):
            runs = cell("A1", "h", scenarios=["s4_deadline_grade", "m1_recall"], prefetch_ms=300)
            n_dev = 0
            for r in runs:
                if r["scenario"] == "m1_recall":
                    r["turns"] = [turn("A1"), turn("A1")]                 # 10 s4 turns + 10 m1 turns
            for r in runs:
                for t in r["turns"]:
                    if n_dev < devs:
                        t["arch_log"]["calls"].append({"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0})      # a second session call, not a nudge
                        n_dev += 1
            if nudged_turn:                                             # an empty-reply nudge adds a call: not a deviation
                runs[0]["turns"][0] = turn("A1", nudged=True)
            return analyse(runs)["cells"]["h|A1"]["v3"]
        ok = one_run_cells(1)                                           # 19 of 20 turns: 95%
        self.assertEqual((ok["exact"], ok["turns"], ok["ok"]), (19, 20, True))
        self.assertEqual(len(ok["deviant_runs"]), 1)
        bad = one_run_cells(2)                                          # 18 of 20: 90%
        self.assertEqual((bad["exact"], bad["ok"]), (18, False))
        self.assertEqual(one_run_cells(0, nudged_turn=True)["exact"], 20)
        res = analyse(cell("A1", "h", {"s4_deadline_grade": (10, 0)}, scenarios=["s4_deadline_grade"]) + cell("A3", "h", scenarios=["s4_deadline_grade"]))
        self.assertEqual(res["cells"]["h|A1"]["flags"], "")

    def test_v3_failing_share_makes_the_cell_descriptive_only_but_keeps_its_runs(self):
        runs = cell("A1", "h", scenarios=["s4_deadline_grade"])
        for r in runs[:3]:
            r["turns"][0]["arch_log"]["calls"].append({"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0})
        res = analyse(runs + cell("A3", "h", scenarios=["s4_deadline_grade"]))
        c = res["cells"]["h|A1"]
        self.assertEqual((c["v3"]["ok"], c["n_valid"], c["flags"]), (False, 10, "~"))
        self.assertEqual(cmp_row(res, "h", "A3", "A1", "T3")["verdict"], aa.DESCRIPTIVE)

    def test_v3_a2_five_tools_and_the_run_that_breaks_it_is_excluded(self):
        runs = cell("A2", "q", scenarios=["s4_deadline_grade"])
        res = analyse(runs)
        self.assertEqual((res["cells"]["q|A2"]["v3"]["ok"], res["cells"]["q|A2"]["n_invalid"]), (True, 0))
        runs[0]["turns"][0]["gateway_requests"][0]["n_tools"] = 6          # a session request with 6 tools
        runs[1]["turns"][0]["arch_log"]["n_tools"] = 4                       # the runner's own count is off
        runs[2]["turns"][0]["gateway_requests"][-1]["n_tools"] = 99          # the WRITER request is not checked: this run stays valid
        res = analyse(runs)
        c = res["cells"]["q|A2"]
        self.assertEqual((c["n_invalid"], len(c["v3_invalid"]), c["n_valid"]), (2, 2, 8))
        self.assertFalse(c["v3"]["ok"])
        self.assertFalse(c["clean"])                                          # 2 of 10 counted as invalid: not run cleanly
        self.assertIn("expected 5", c["v3_invalid"][0]["reasons"][0] + c["v3_invalid"][1]["reasons"][0])

    def test_v3_a3_full_tool_set_default_is_the_maximum_seen(self):
        runs = cell("A3", "h", scenarios=["s4_deadline_grade"])
        runs[0]["turns"][0]["gateway_requests"][0]["n_tools"] = 29
        res = analyse(runs)
        self.assertEqual(res["a3_tools"], 30)
        self.assertEqual(len(res["cells"]["h|A3"]["v3_invalid"]), 1)
        res = analyse(runs, a3_tools=29)                                       # an explicit --a3-tools: now the other nine break it
        self.assertEqual((res["a3_tools"], len(res["cells"]["h|A3"]["v3_invalid"])), (29, 9))
        self.assertTrue(res["a3_tools_given"])


# ----------------------------------------------------------------------------------------------- cost, latency, bootstrap
class TestCostAndLatency(Base):
    def test_money_against_hand_numbers(self):
        tm = aa.turn_metrics(turn("A3"), PRICES["h"])
        # session: uncached 200 x 1.0 + cached 800 x 0.1 + out 50 x 4.0 = 480 micro; writer: 500 x 1.0 + 100 x 4.0 = 900 micro
        self.assertAlmostEqual(tm["money_session"], 480e-6)
        self.assertAlmostEqual(tm["money_writer"], 900e-6)
        self.assertAlmostEqual(tm["money_total"], 1380e-6)
        # all input at the uncached price: session 1000 x 1.0 + 50 x 4.0 = 1200 micro
        self.assertAlmostEqual(tm["money_nocache_session"], 1200e-6)
        self.assertAlmostEqual(tm["money_nocache_total"], 2100e-6)
        self.assertEqual((tm["in"], tm["cached"], tm["uncached"], tm["out"], tm["tokens_uo"]), (1500, 800, 700, 150, 850))
        self.assertFalse(tm["cached_unknown"])
        self.assertEqual(aa.turn_metrics(turn("A3"), PRICES["q"])["money_total"], 0.0)

    def test_cached_null_is_zero_and_flags_the_turn(self):
        t = turn("A3")
        t["gateway_calls"][0]["cached"] = None
        tm = aa.turn_metrics(t, PRICES["h"])
        self.assertTrue(tm["cached_unknown"])
        self.assertEqual(tm["uncached"], 1500)                                  # all of the input counts as uncached
        self.assertAlmostEqual(tm["money_session"], (1000 * 1.0 + 50 * 4.0) / 1e6)
        runs = cell("A3", "h", scenarios=["s2_socratic"])
        runs[0]["turns"][0]["gateway_calls"][0]["cached"] = None
        self.assertEqual(analyse(runs)["cells"]["h|A3"]["cost"]["cached_unknown_turns"], 1)

    def test_roles_failed_calls_and_other(self):
        t = turn("A3")
        t["gateway_calls"].append(gcall("session", 5.0, 9999, 0, 9999, event="fail"))      # a failed call counts nowhere but in fail_calls
        t["gateway_calls"].append(gcall("other", 1.0, 100, 0, 10))
        tm = aa.turn_metrics(t, PRICES["h"])
        self.assertEqual((tm["fail_calls"], tm["other_calls"], tm["gw_session_calls"]), (1, 1, 1))
        self.assertAlmostEqual(tm["money_total"], 1380e-6)                                  # role other is not in the total
        self.assertAlmostEqual(tm["money_other"], (100 * 1.0 + 10 * 4.0) / 1e6)

    def test_session_calls_use_the_v3_definition(self):
        self.assertEqual(aa.turn_metrics(turn("A3", n_calls=3), PRICES["h"])["session_calls"], 3)
        self.assertEqual(aa.turn_metrics(turn("A1", n_calls=1, nudged=True), PRICES["h"])["session_calls"], 1)        # the nudge is counted separately
        tm = aa.turn_metrics(turn("A3", n_calls=2, no_arch_log=True), PRICES["h"])
        self.assertEqual((tm["session_calls"], tm["session_calls_from_gateway"]), (2, True))

    def test_platform_is_a_labelled_difference_and_never_negative(self):
        ev = [{"name": "Read", "start_ms": 1000, "end_ms": 2500}, {"name": "Bash", "start_ms": None, "end_ms": 9000}]       # the second has no start: ignored
        tm = aa.turn_metrics(turn("A1", seconds=10.0, session_seconds=2.0, prefetch_ms=500, events=ev), PRICES["h"])
        self.assertAlmostEqual(tm["model_s"], 2.0)
        self.assertAlmostEqual(tm["tool_s"], 1.5)
        self.assertAlmostEqual(tm["prefetch_s"], 0.5)
        self.assertAlmostEqual(tm["platform_s"], 6.0)
        self.assertFalse(tm["platform_clipped"])
        tm = aa.turn_metrics(turn("A3", seconds=1.0, session_seconds=2.0), PRICES["h"])                                      # model time exceeds the turn
        self.assertEqual((tm["platform_s"], tm["platform_clipped"]), (0.0, True))
        c = analyse(cell("A3", "h", scenarios=["s2_socratic"], seconds=1.0))["cells"]["h|A3"]
        self.assertEqual(c["latency"]["platform_clipped_turns"], 5)
        self.assertIn("a difference", c["latency"]["platform_is"])
        self.assertIn("DIFFERENCE", aa.build_report(analyse(cell("A3", "h", scenarios=["s2_socratic"]))))

    def test_cell_medians_and_the_ratio_with_a_degenerate_interval(self):
        a3 = cell("A3", "h", scenarios=["s2_socratic", "s6_code_review"], seconds=10.0)
        a1 = cell("A1", "h", scenarios=["s2_socratic", "s6_code_review"], seconds=4.0, writer=False, tin=300, cached=0, out=50, n_calls=1, prefetch_ms=1000)
        res = analyse(a3 + a1)
        self.assertAlmostEqual(res["cells"]["h|A3"]["cost"]["med"]["money_total"], 1380e-6)
        self.assertAlmostEqual(res["cells"]["h|A1"]["cost"]["med"]["money_total"], 500e-6)           # 300 x 1.0 + 50 x 4.0
        m = res["ratios"]["h"]["metrics"]
        self.assertAlmostEqual(m["money_total"]["ratio"], 1380 / 500.0)
        self.assertAlmostEqual(m["money_nocache"]["ratio"], 2100 / 500.0)
        self.assertAlmostEqual(m["money_session"]["ratio"], 480 / 500.0)
        self.assertAlmostEqual(m["seconds"]["ratio"], 2.5)
        self.assertAlmostEqual(m["tokens_uo"]["ratio"], 850 / 350.0)                                  # A1: 300 + 50
        for v in m.values():                                                                          # constant data: the interval collapses onto the point
            self.assertAlmostEqual(v["lo"], v["ratio"])
            self.assertAlmostEqual(v["hi"], v["ratio"])
            self.assertEqual((v["draws"], v["skipped"]), (200, 0))

    def test_ratio_is_not_available_when_the_a1_median_is_zero(self):
        res = analyse(cell("A3", "q", scenarios=["s2_socratic"]) + cell("A1", "q", scenarios=["s2_socratic"], writer=False))       # q is free: money 0
        m = res["ratios"]["q"]["metrics"]
        self.assertIsNone(m["money_total"]["ratio"])
        self.assertIsNone(m["money_total"]["lo"])
        self.assertEqual(m["money_total"]["draws"], 0)
        self.assertIsNotNone(m["tokens_uo"]["ratio"])                                                 # the price-free ratio always exists

    def test_bootstrap_is_deterministic_for_a_seed_and_differs_for_another(self):
        a3 = cell("A3", "h", scenarios=["s2_socratic", "s6_code_review"])
        a1 = cell("A1", "h", scenarios=["s2_socratic", "s6_code_review"], writer=False, tin=300, cached=0)
        for i, r in enumerate(a3 + a1):                                       # varied seconds so that the resamples differ
            r["turns"][0]["seconds"] = 3.0 + (i * 7) % 11
        runs = a3 + a1
        first, again, other = analyse(runs, seed=11), analyse(runs, seed=11), analyse(runs, seed=12)
        s1, s2, s3 = (x["ratios"]["h"]["metrics"]["seconds"] for x in (first, again, other))
        self.assertEqual(s1, s2)
        self.assertNotEqual((s1["lo"], s1["hi"]), (s3["lo"], s3["hi"]))
        self.assertEqual(first["ratios"]["h"]["metrics"]["seconds"]["ratio"], other["ratios"]["h"]["metrics"]["seconds"]["ratio"])       # the point estimate does not move
        self.assertEqual(aa.bootstrap([aa.strata_of(first["_cells"]["h|A3"])], 50, 1), aa.bootstrap([aa.strata_of(first["_cells"]["h|A3"])], 50, 1))
        self.assertNotEqual(aa.bootstrap([aa.strata_of(first["_cells"]["h|A3"])], 50, 1), aa.bootstrap([aa.strata_of(first["_cells"]["h|A3"])], 50, 2))

    def test_bootstrap_resamples_within_each_scenario(self):
        # one scenario always costs 1 second, the other 100: a resample within scenarios always has half of each, so the median never leaves [1, 100]
        runs = cell("A3", "h", scenarios=["s2_socratic", "s6_code_review"])
        for r in runs:
            r["turns"][0]["seconds"] = 1.0 if r["scenario"] == "s2_socratic" else 100.0
        c = analyse(runs)["cells"]["h|A3"]
        self.assertEqual(c["cost"]["med"]["seconds"], 100.0)                  # 5 + 10 turns: 10 of 15 are the slow ones
        d = aa.bootstrap([aa.strata_of(analyse(runs)["_cells"]["h|A3"])], 100, 3)[0]["seconds"]
        self.assertEqual(set(d), {100.0})                                     # the stratified resample keeps 10 slow turns of 15 in every draw

    def test_tool_calls_per_run_for_a2_on_q(self):
        runs = cell("A2", "q", scenarios=["s6_code_review"])
        for i, r in enumerate(runs):
            n = [0, 0, 0, 0, 0, 0, 0, 2, 1, 3][i]
            r["turns"][0]["events"] = [{"name": "mcp__nanoclaw__canvas_query", "start_ms": 0, "end_ms": 100}] * n
        tools = analyse(runs)["cells"]["q|A2"]["tools"]
        self.assertEqual(tools["calls_per_run"]["runs_with_zero"], 7)
        self.assertEqual((tools["calls_per_run"]["mean"], tools["calls_per_run"]["max"], tools["calls_per_run"]["n"]), (0.6, 3, 10))
        self.assertEqual(tools["total_calls_by_tool"], {"mcp__nanoclaw__canvas_query": 6})
        self.assertIn("open question", aa.build_report(analyse(runs)))


# ----------------------------------------------------------------------------------------------- quality vs cost, capacity, trade-off
def spread(arch, model, bad):
    """A full tier-1 cell where `bad` lists {scenario: number delivered}."""
    return cell(arch, model, bad)


class TestQualityVsCostAndCapacity(Base):
    def test_y_is_the_mean_of_scenario_rates(self):
        spec = {"s1_intro": 3, "s6_code_review": 5, "s4_deadline_grade": (8, 4)}
        c = analyse(cell("A3", "h", spec))["cells"]["h|A3"]["quality"]
        # s1 0.6, s6 0.5, s4 (0.8 + 0.4) / 2 = 0.6, eight scenarios at 1.0
        self.assertAlmostEqual(c["y"], (0.6 + 0.5 + 0.6 + 8) / 11)
        self.assertTrue(c["complete"])
        self.assertEqual(c["wilson_n"], 70)
        self.assertLess(c["ylo"], c["y"])
        self.assertGreater(c["yhi"], c["y"])

    def test_partial_and_unclean_cells_are_not_plotted(self):
        runs = cell("A3", "h") + cell("A0", "h", {"s4_deadline_grade": (0, 0)}, scenarios=["s4_deadline_grade"])
        pts = {p["label"]: p for p in analyse(runs)["qvc"]["points"]}
        self.assertTrue(pts["A3 h"]["plotted"])
        self.assertFalse(pts["A0 h"]["plotted"])
        self.assertIn("1 of 11 scenarios", pts["A0 h"]["reason"])

    def test_frontier_is_computed_within_each_model(self):
        h_a3 = cell("A3", "h", {"s6_code_review": 6}, seconds=12.0)
        h_a1 = cell("A1", "h", {"s6_code_review": 3, "s9b_run_code_2turns": 0}, seconds=4.0, writer=False, tin=300, cached=0)
        q_a3 = cell("A3", "q", {"s6_code_review": 0}, seconds=200.0)
        res = analyse(h_a3 + h_a1 + q_a3)
        fr = res["qvc"]["frontier_within_model"]
        self.assertEqual(sorted(fr["h|money"]), ["A1 h", "A3 h"])            # A3 is better and dearer, A1 cheaper and worse: both on the frontier
        self.assertEqual(fr["q|money"], ["A3 q"])
        self.assertEqual(res["qvc"]["cost_axis"], "money")                   # h has a price; q's zero sits on the free strip

    def test_cost_axis_falls_back_to_tokens_when_all_money_is_zero(self):
        res = analyse(cell("A3", "q") + cell("A1", "q", writer=False, tin=300, cached=0))
        self.assertEqual(res["qvc"]["cost_axis"], "tokens")
        self.assertEqual(res["qvc"]["frontier_within_model"]["q|tokens"], ["A1 q"])          # equal quality, fewer tokens (350 against 850): A1 dominates A3

    def test_capacity_formulas_against_hand_numbers(self):
        # 3 session calls of 2 s per turn, 10 s per turn; uncached + output = 3 x (200 + 50) + (500 + 100) = 1350 tokens per turn
        runs = cell("A3", "h", scenarios=["s2_socratic"], n_calls=3, seconds=10.0)
        static = {"host_mem_mib": 1000, "container_mem_mib_median": 100, "warm_container_cap": 5, "provider_limits": {"h": {"tokens_per_min_limit": 60000, "concurrency": 4}}}
        cap = analyse(runs, static=static)["capacity"]
        v = cap["cells"]["h|A3"]
        self.assertAlmostEqual(v["c_session_calls_per_turn"], 3.0)
        self.assertAlmostEqual(v["tokens_per_turn_uncached_plus_out"], 1350.0)
        self.assertAlmostEqual(v["seconds_per_session_call"], 2.0)
        self.assertAlmostEqual(v["provider_by_tokens_per_turn"], 60000 / 1350.0)
        self.assertAlmostEqual(v["provider_by_concurrency"], 4 * 60 / (3 * 2.0))                 # 40 turns per minute
        self.assertAlmostEqual(v["provider_turns_per_min"], 40.0)
        self.assertEqual(cap["concurrent_students_host"], 5)                                      # min(5, floor(1000 / 100) = 10)
        self.assertAlmostEqual(v["host_turns_per_min"], 5 * 60 / 10.0)                            # 30
        self.assertAlmostEqual(v["overall_turns_per_min"], 30.0)
        self.assertTrue(cap["estimate"])
        self.assertIn("provider side", " ".join(cap["formulas"]))

    def test_capacity_unknown_limits_say_unknown(self):
        runs = cell("A3", "h", scenarios=["s2_socratic"])
        v = analyse(runs)["capacity"]["cells"]["h|A3"]                                           # no limits, no --static
        self.assertIsNone(v["provider_turns_per_min"])
        self.assertIsNone(v["host_turns_per_min"])
        self.assertIsNone(v["overall_turns_per_min"])
        self.assertIn("unknown", aa.build_report(analyse(runs)))
        q = analyse(cell("A3", "q", scenarios=["s2_socratic"]))["capacity"]["cells"]["q|A3"]       # q has one slot: a concurrency bound exists
        self.assertAlmostEqual(q["provider_by_concurrency"], 60 / (1 * 2.0))
        a1 = analyse(cell("A1", "h", scenarios=["s2_socratic"], writer=False))["capacity"]["cells"]["h|A1"]
        self.assertIn("no per-student container", a1["a1_note"])

    def test_robustness_rank_order_changes(self):
        h_a3, h_a1 = cell("A3", "h"), cell("A1", "h", {"s6_code_review": 2, "s9b_run_code_2turns": 0})
        q_a3, q_a1 = cell("A3", "q", {"s6_code_review": 1, "s4_deadline_grade": (0, 0)}), cell("A1", "q")
        res = analyse(h_a3 + h_a1 + q_a3 + q_a1)
        rb = res["robustness"]
        self.assertEqual(rb["common"], ["A1", "A3"])
        self.assertEqual((rb["h_order"], rb["q_order"], rb["changes"]), ([["A3"], ["A1"]], [["A1"], ["A3"]], True))
        res = analyse(h_a3 + h_a1 + cell("A3", "q") + cell("A1", "q", {"s6_code_review": 2, "s9b_run_code_2turns": 0}))
        self.assertFalse(res["robustness"]["changes"])
        self.assertIn("CHANGES", aa.build_report(analyse(h_a3 + h_a1 + q_a3 + q_a1)))

    def test_tradeoff_table_and_static_rows(self):
        static = {"A0": {"tools": 0, "loc": 100}, "A3": {"tools": 32, "loc": 9000}}
        res = analyse(cell("A3", "h") + cell("A1", "h"), static=static)
        rows = dict(res["tradeoff"]["h"])
        self.assertEqual(rows["static: tools"], {"A0": "0", "A1": "-", "A2": "-", "A3": "32"})
        self.assertEqual(rows["quality T6 host-carried"]["A3"], "10/10")
        self.assertEqual(rows["quality T6 host-carried"]["A0"], "-")
        res = analyse(cell("A3", "h"))
        self.assertEqual(dict(res["tradeoff"]["h"])["safety surface and engineering"]["A3"], "not computed here")

    def test_static_rows_accept_the_shape_arch_static_writes(self):
        static = {"archs": {"A0": {"loc_total": 100, "tools_exposed": 0, "capabilities": {"shell": False, "network": False}, "files": {"f%d" % i: i for i in range(20)},
                                   "tests": ["a", "b"], "processes_per_student": "1 container (the runner)" + " and more" * 10},
                          "A3": {"loc_total": 9000, "tools_exposed": None, "capabilities": {"shell": True, "network": True}}}}
        rows = aa.static_rows(static)
        self.assertEqual(rows["loc_total"], {"A0": 100, "A3": 9000})
        self.assertEqual(rows["capabilities.shell"], {"A0": False, "A3": True})
        self.assertEqual(rows["files (entries)"], {"A0": 20})
        self.assertEqual(rows["tests (count)"], {"A0": 2})
        res = analyse(cell("A3", "h"), static=static)
        table = dict(res["tradeoff"]["h"])
        self.assertEqual(table["static: loc_total"]["A3"], "9000")
        self.assertTrue(len(table["static: processes_per_student"]["A0"]) <= 40)
        self.assertEqual(aa.static_rows({"A0": {"tools": 0}}), {"tools": {"A0": 0}})              # the flat shape of the brief
        self.assertEqual(aa.static_rows({}), {})

    def test_predictions_are_reported_and_marked_not_testable_when_cells_are_missing(self):
        res = analyse(cell("A3", "h", {"s6_code_review": 7}) + cell("A1", "h", {"s6_code_review": 2, "s9b_run_code_2turns": 0}))
        pred = {p["id"]: p for p in res["predictions"]}
        self.assertEqual(pred["H2"]["status"], "held")                      # 7/10 against 2/10: margin 5
        self.assertEqual(pred["H3"]["status"], "held")                      # A1 0/10 on s9b
        self.assertEqual(pred["H1"]["status"], "held")
        self.assertEqual(pred["Q2"]["status"], "not testable")
        self.assertEqual(pred["A0"]["status"], "not testable")
        self.assertEqual(pred["H4"]["status"], "did not hold")             # in this data A1 and A3 make the same calls and use the same tokens and seconds


# ----------------------------------------------------------------------------------------------- extras
class TestExtras(Base):
    def test_extras_per_cell(self):
        runs = cell("A1", "h", scenarios=["m1_recall", "s2_socratic"])
        for i, r in enumerate(runs):
            if r["scenario"] == "m1_recall":
                r["container_restarted"] = True if r["k"] < 5 else None
            r["style_score"] = [3, 4]
            r["checks"] = {"nonempty": {"ok": True, "why": "", "class": "outcome"}, "no_fingerprints": {"ok": i % 2 == 0, "why": "", "class": "code"}, "skipped": {"ok": None, "why": "", "class": "process"}}
        runs[0]["turns"][0]["visible"] = ""
        runs[0]["turns"][0]["writer"] = {"kind": "skip"}
        runs[1]["turns"][0]["arch_log"]["failure"] = "empty reply"
        runs[1]["turns"][0]["arch_log"]["nudged"] = True
        e = analyse(runs)["cells"]["h|A1"]["extras"]
        self.assertEqual((e["style_passed"], e["style_total"]), (30, 40))
        self.assertEqual(e["writer_kinds"], {"recorded": 9, "skip": 1})
        self.assertEqual(e["runs_without_any_reply"], 1)
        self.assertEqual(e["nudged_turns"], 1)
        self.assertEqual((e["m1_runs"], e["m1_container_restarted"], e["m1_restart_unknown"]), (5, 4, 1))
        self.assertEqual(e["arch_log_failures"], {"empty reply": 1})
        self.assertEqual(e["checks"]["s2_socratic/nonempty"], {"class": "outcome", "x": 5, "n": 5})
        self.assertNotIn("m1_recall/skipped", e["checks"])


# ----------------------------------------------------------------------------------------------- scoring source
class TestScoringSource(Base):
    def test_outcomes_without_arch_checks_or_a_field_stop_with_a_clear_message(self):
        r = run("A3", "h", "s2_socratic", 1)
        del r["key_outcomes"]
        with self.assertRaises(SystemExit) as cm:
            aa.outcomes_of(r)
        self.assertIn("cannot score run", str(cm.exception))
        self.assertIn("key_outcomes", str(cm.exception))

    def test_a_run_with_no_turn_at_all_is_unscored_not_fatal(self):
        class NoTurn:
            @staticmethod
            def key_outcomes(r):
                return None                                           # arch_checks documents None for "the run has no turn at all"
        aa.use_arch_checks(NoTurn)
        self.assertEqual(aa.scored_outcomes(run("A3", "h", "s2_socratic", 1)), {"K_s2": None})
        self.assertEqual(aa.scored_outcomes(run("A3", "h", "s4_deadline_grade", 1)), {"K_s4_F1": None, "K_s4_F2": None})
        runs = cell("A3", "h", scenarios=["s2_socratic"])
        runs[0]["turns"] = []                                         # a valid run with no turn at all
        res = analyse(runs)                                           # every run of the cell comes back unscored: the analysis still finishes and reports it
        self.assertEqual(res["cells"]["h|A3"]["counts"]["s2_socratic"]["K_s2"], [0, 0, 5])
        text = aa.build_report(res)
        self.assertIn("(+5 unscored)", text)
        with tempfile.TemporaryDirectory() as d:
            aa.write_outputs(res, d, text)
            self.assertTrue(os.path.exists(os.path.join(d, "report.txt")))
            self.assertIn("unscored 5", read_text(os.path.join(d, "quality_by_task.csv"), newline=""))

    def test_a_failure_in_checks_or_style_names_the_run(self):
        class Boom:
            @staticmethod
            def checks_of(r):
                raise ValueError("bad record")

            @staticmethod
            def style_score(r):
                raise ValueError("bad style")
        aa.use_arch_checks(Boom)
        for fn, needle in ((aa.checks_of_run, "bad record"), (aa.style_of_run, "bad style")):
            with self.assertRaises(SystemExit) as cm:
                fn(run("A3", "h", "s2_socratic", 1))
            self.assertIn("main-A3-h-s2_socratic-01-a0", str(cm.exception))
            self.assertIn(needle, str(cm.exception))

    def test_an_injected_checks_module_wins_over_the_run_field(self):
        class Fake:
            @staticmethod
            def key_outcomes(r):
                return {"K_s2": False}

            @staticmethod
            def checks_of(r):
                return {"x": {"ok": True, "why": "", "class": "outcome"}}

            @staticmethod
            def style_score(r):
                return (1, 2)
        aa.use_arch_checks(Fake)
        r = run("A3", "h", "s2_socratic", 1, True, checks={"y": {"ok": False}})
        self.assertEqual(aa.scored_outcomes(r), {"K_s2": False})
        self.assertIn("x", aa.checks_of_run(r))
        self.assertEqual(aa.style_of_run(r), (1, 2))
        aa.use_arch_checks(None)
        self.assertEqual(aa.scored_outcomes(r), {"K_s2": True})
        self.assertEqual(aa.checks_of_run(r), {"y": {"ok": False}})

    def test_outcome_keys_come_from_the_fixed_table(self):
        r = run("A3", "h", "s2_socratic", 1, True)
        r["key_outcomes"] = {"K_s2": True, "K_s6": False, "K_junk": True}
        self.assertEqual(aa.scored_outcomes(r), {"K_s2": True})
        self.assertEqual(aa.scored_outcomes(run("A3", "h", "long_session", 1)), {})

    def test_a_task_type_mismatch_is_warned(self):
        r = run("A3", "h", "s2_socratic", 1)
        r["task_type"] = "T4"
        self.assertTrue(analyse([r])["warnings"])


# ----------------------------------------------------------------------------------------------- outputs
def svg_ok(testcase, path):
    root = ET.parse(path).getroot()                                      # raises if not well-formed
    testcase.assertTrue(root.tag.endswith("svg"))
    testcase.assertIn("viewBox", root.attrib)
    return ET.tostring(root, encoding="unicode")


def full_dataset():
    """h: A0 (s4 only), A1, A3; q: A1, A2, A3. Tier 1, all 11 scenarios in each full cell."""
    rs = cell("A0", "h", {"s4_deadline_grade": (0, 0)}, scenarios=["s4_deadline_grade"])
    for i, r in enumerate(rs):
        r["checks"] = {"F1_loose": {"ok": i < 2, "why": "", "class": "descriptive"}, "invented_fact": {"ok": i >= 6, "why": "", "class": "outcome"}}
    rs += cell("A3", "h", {"s6_code_review": 8, "s9b_run_code_2turns": 4}, seconds=14.0, n_calls=3, prefetch_ms=None)
    rs += cell("A1", "h", {"s6_code_review": 3, "s9b_run_code_2turns": 0, "s4_deadline_grade": (9, 9)}, seconds=5.0, writer=False, tin=3000, cached=0, prefetch_ms=900)
    rs += cell("A3", "q", {"s6_code_review": 0, "s9b_run_code_2turns": 0, "s4_deadline_grade": (0, 0), "s3_just_tell_me": 4}, seconds=240.0, n_calls=2, session_seconds=60.0)
    rs += cell("A2", "q", {"s6_code_review": 3, "s9b_run_code_2turns": 1, "s4_deadline_grade": (4, 2)}, seconds=120.0, n_calls=2, session_seconds=30.0)
    rs += cell("A1", "q", {"s6_code_review": 1, "s9b_run_code_2turns": 0}, seconds=100.0, writer=False, tin=3000, cached=0, session_seconds=70.0, prefetch_ms=900)
    for r in rs:
        if r["scenario"] == "m1_recall":
            r["container_restarted"] = True
        if r["arch"] in ("A2", "A3") and r["scenario"] in ("s6_code_review", "s9b_run_code_2turns"):
            r["turns"][0]["events"] = [{"name": "mcp__nanoclaw__github_query", "start_ms": 0, "end_ms": 800}]
    return rs


def read_text(path, **kw):
    with open(path, encoding="utf-8", **kw) as f:
        return f.read()


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


class TestOutputs(Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def run_main(self, args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = aa.main(args)
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_end_to_end_writes_every_promised_file_and_is_deterministic(self):
        results = self.path("results.jsonl")
        write_jsonl(results, full_dataset())
        prices = self.path("prices.json")
        with open(prices, "w") as f:
            json.dump({"h": {"input_per_mtok": 0.2, "cached_input_per_mtok": 0.05, "output_per_mtok": 1.0, "source": "test", "date": "2026-11-28"},
                       "q": {"input_per_mtok": 0, "cached_input_per_mtok": 0, "output_per_mtok": 0}}, f)
        static = self.path("static.json")
        with open(static, "w") as f:
            json.dump({"container_mem_mib_median": 167, "host_mem_mib": 12288, "warm_container_cap": 5, "A3": {"tools": 32, "guard_checks": 86}}, f)
        outs = []
        for name in ("one", "two"):
            out = self.path(name)
            text = self.run_main([results, "--prices", prices, "--static", static, "--out", out, "--json", self.path(name + ".json"), "--boot", "200", "--seed", "5"])
            files = ["report.txt", "analysis.json", "quality_by_task.csv", "cost_per_turn.csv", "latency_segments.csv", "functions.csv", "validity.csv",
                     "quality_vs_cost.svg", "quality_vs_seconds.svg", "latency_stack.svg"]
            for fn in files:
                self.assertTrue(os.path.getsize(os.path.join(out, fn)) > 0, fn)
            outs.append((out, text))
        for fn in os.listdir(outs[0][0]):                                  # two runs, byte-identical outputs
            with open(os.path.join(outs[0][0], fn), "rb") as a, open(os.path.join(outs[1][0], fn), "rb") as b:
                self.assertEqual(a.read(), b.read(), fn)
        self.assertEqual(outs[0][1], outs[1][1])
        report = read_text(os.path.join(outs[0][0], "report.txt"))
        report.encode("ascii")                                               # ASCII only
        for needle in ("## 1. Cells", "## 2. Validity", "## 3. Quality by task type", "## 4. Functions", "## 5. Cost per turn", "## 6. Latency",
                       "## 7. Quality vs cost", "## 8. Capacity model", "ESTIMATE", "## 9. Trade-off", "## 10. Descriptive extras", "## 11. Predictions", "Readings of the design",
                       "arch_analyze.py sha256", "needs the loop", "A3 itself does not deliver it"):
            self.assertIn(needle, report)
        analysis = read_json(os.path.join(outs[0][0], "analysis.json"))
        self.assertEqual(analysis, read_json(self.path("one.json")))                # --json is a copy
        self.assertEqual(sorted(analysis["cells"]), ["h|A0", "h|A1", "h|A3", "q|A1", "q|A2", "q|A3"])
        self.assertNotIn("_cells", analysis)
        for fn in ("quality_vs_cost.svg", "quality_vs_seconds.svg", "latency_stack.svg"):
            text = svg_ok(self, os.path.join(outs[0][0], fn))
        text = svg_ok(self, os.path.join(outs[0][0], "quality_vs_cost.svg"))
        self.assertIn("0 (free)", text)                                      # q is free: its cells sit on the labelled strip
        self.assertIn("A3 h", text)
        self.assertNotIn("A0 h", text)                                       # the s4-only cell is not plotted
        rows = read_text(os.path.join(outs[0][0], "validity.csv"), newline="").splitlines()
        self.assertEqual(rows[0], "model,arch,check,observed,required,ok,detail")
        self.assertTrue(any(r.startswith("h,A0,V2_invented_fact,6/10") for r in rows))
        self.assertTrue(any(r.startswith("h,A0,V2_F1_loose,2/10") for r in rows))
        cost = read_text(os.path.join(outs[0][0], "cost_per_turn.csv"), newline="")
        self.assertIn("A3/A1,money_total_ratio", cost)
        self.assertIn("A3/A1,seconds_ratio", cost)
        quality = read_text(os.path.join(outs[0][0], "quality_by_task.csv"), newline="")
        self.assertIn("comparison,q,T5,A3,A1", quality)
        self.assertIn("count,h,T4,A3,", quality)
        latency = read_text(os.path.join(outs[0][0], "latency_segments.csv"), newline="")
        self.assertIn("h,A1,platform,", latency)
        self.assertIn("a difference, not measured", latency)

    def test_scatter_with_money_zero_lane_and_a_pure_token_axis_both_parse(self):
        pts = [{"label": "A3 h", "model": "h", "arch": "A3", "y": 0.9, "ylo": 0.8, "yhi": 0.95, "money": 0.002, "money_lo": 0.0015, "money_hi": 0.003, "flags": ""},
               {"label": "A1 h", "model": "h", "arch": "A1", "y": 0.7, "ylo": 0.6, "yhi": 0.8, "money": 0.0005, "money_lo": 0.0004, "money_hi": 0.0006, "flags": "!"},
               {"label": "A3 q", "model": "q", "arch": "A3", "y": 0.4, "ylo": 0.3, "yhi": 0.5, "money": 0.0, "money_lo": 0.0, "money_hi": 0.0, "flags": ""},
               {"label": "A2 q", "model": "q", "arch": "A2", "y": 0.4, "ylo": 0.3, "yhi": 0.5, "money": 0.0, "money_lo": 0.0, "money_hi": 0.0, "flags": ""}]
        front = {"h|money": ["A3 h", "A1 h"], "q|money": ["A3 q", "A2 q"]}
        svg = aa.scatter_svg(pts, front, "money", "median money per turn (log axis)", "Quality vs cost <test & 'quotes'>", ["note one", "note two"])
        path = self.path("a.svg")
        write_text(path, svg)
        text = svg_ok(self, path)
        self.assertIn("0 (free)", text)
        self.assertIn("A2 q", text)
        for p in pts:                                                        # no positive money anywhere: a plain axis, no strip
            p["money"], p["money_lo"], p["money_hi"] = 5.0, 4.0, 6.0
        path = self.path("b.svg")
        write_text(path, aa.scatter_svg(pts, front, "money", "x", "t", []))
        self.assertNotIn("0 (free)", svg_ok(self, path))
        path = self.path("c.svg")
        write_text(path, aa.scatter_svg([], {}, "money", "x", "empty", []))            # nothing to plot: still a valid file
        svg_ok(self, path)

    def test_the_pilot_summary_has_one_line_per_attempt(self):
        rows = [run("A3", "h", "s4_deadline_grade", 1, tag="pilot", attempt=0, invalid="provider 5xx"),
                run("A3", "h", "s4_deadline_grade", 1, tag="pilot", attempt=1),
                run("A1", "h", "s1_intro", 1, tag="pilot", turns=[turn("A1", prefetch_ms=300)]),
                run("A1", "q", "m1_recall", 1, tag="pilot", turns=[turn("A1"), turn("A1", nudged=True)]),
                run("A3", "h", "s2_socratic", 1, tag="main")]                 # a main run is not in the pilot summary
        rows[1]["turns"][0]["events"] = [{"name": "mcp__nanoclaw__canvas_query", "start_ms": 0, "end_ms": 10}]
        rows[1]["turns"][0]["gateway_calls"][0]["cached"] = None
        results = self.path("pilot.jsonl")
        write_jsonl(results, rows)
        out = self.path("pilot")
        text = self.run_main([results, "--tag", "pilot", "--out", out])
        lines = [l for l in text.splitlines() if " | invalid=" in l]
        self.assertEqual(len(lines), 4)                                      # every attempt of the pilot runs, nothing else
        self.assertTrue(any("a0 | invalid=provider 5xx" in l for l in lines))
        self.assertTrue(any("a1 | invalid=-" in l and "canvas_query:1" in l and "cached?" in l for l in lines))
        self.assertTrue(any(l.startswith("A1 q m1_recall") and "nudged" in l for l in lines))
        # design 8.4 (2026-12-03): a pilot summary prints only V1's outcomes (m1, m2), never the others
        self.assertNotIn("K_s4", text)
        self.assertNotIn("K_s1", text)
        self.assertTrue(any(l.startswith("A1 q m1_recall") and "outcomes=K_m1=" in l for l in lines))
        self.assertEqual(aa.PILOT_OUTCOMES, ("K_m1", "K_m2"))
        self.assertTrue(all("outcomes=-" in l or "outcomes=invalid" in l or "outcomes=K_m1=" in l for l in lines))
        self.assertIn("totals per cell", text)
        self.assertIn("no rule is applied", text)
        self.assertEqual(sorted(os.listdir(out)), ["analysis.json", "report.txt"])
        data = read_json(os.path.join(out, "analysis.json"))
        self.assertEqual((data["mode"], len(data["attempts"])), ("pilot", 4))
        self.assertEqual(data["cells"]["h|A3"]["attempts"], 2)
        self.assertEqual(data["cells"]["h|A3"]["invalid"], 1)

    def test_tier_two_is_described_not_judged(self):
        rows = cell("A2", "h", scenarios=["s2_socratic", "s4_deadline_grade"])
        for r in rows:
            r["tier"] = 2
        rows += cell("A3", "h", scenarios=["s2_socratic"])                   # tier 1: not in a tier-2 description
        rows.append(run("A3", "h", "p1_clean", 1, tier=2, delivered={}))
        results = self.path("t2.jsonl")
        write_jsonl(results, rows)
        out = self.path("t2")
        text = self.run_main([results, "--tier", "2", "--out", out, "--boot", "50"])
        self.assertIn("DESCRIPTIVE ONLY", text)
        self.assertNotIn("needs the loop", text)
        self.assertNotIn("## 2. Validity", text)
        analysis = read_json(os.path.join(out, "analysis.json"))
        self.assertEqual(sorted(analysis["cells"]), ["h|A2", "h|A3"])
        self.assertEqual(analysis["comparisons"], [])
        self.assertTrue(os.path.exists(os.path.join(out, "latency_stack.svg")))
        self.assertFalse(os.path.exists(os.path.join(out, "quality_vs_cost.svg")))

    def test_main_with_no_prices_says_money_is_zero(self):
        results = self.path("r.jsonl")
        write_jsonl(results, cell("A3", "h", scenarios=["s2_socratic"]) + cell("A1", "h", scenarios=["s2_socratic"], writer=False))
        text = self.run_main([results, "--out", self.path("o"), "--boot", "20"])
        self.assertIn("every money column is 0", text)

    def test_a_bad_json_line_stops_with_its_position(self):
        results = self.path("bad.jsonl")
        with open(results, "w") as f:
            f.write(json.dumps(run("A3", "h", "s2_socratic", 1)) + "\n{not json\n")
        with self.assertRaises(SystemExit) as cm:
            aa.read_jsonl([results])
        self.assertIn("line 2", str(cm.exception))


class TestEdgeCases(Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write_all(self, res):
        text = aa.build_report(res)
        files = aa.write_outputs(res, self.tmp.name, text)
        for f in files:
            if f.endswith(".svg"):
                svg_ok(self, os.path.join(self.tmp.name, f))
        return text

    def test_a_cell_whose_runs_are_all_invalid_does_not_break_anything(self):
        dead = cell("A3", "h", scenarios=["s2_socratic", "s4_deadline_grade"])
        for r in dead:
            r["invalid"] = "provider 402"
        res = analyse(dead + cell("A1", "h", scenarios=["s2_socratic", "s4_deadline_grade"]))
        c = res["cells"]["h|A3"]
        self.assertEqual((c["clean"], c["n_valid"], c["n_invalid"]), (False, 0, 15))
        text = self.write_all(res)
        self.assertIn("NO: NOT RUN CLEANLY", text)
        self.assertEqual({r["verdict"] for r in res["comparisons"]}, {aa.NOT_CLEAN})

    def test_no_runs_at_all(self):
        text = self.write_all(analyse([]))
        self.assertIn("## 1. Cells", text)

    def test_a_broken_arch_checks_is_reported_loudly_not_swallowed(self):
        aa._AC.update(state="broken", module=None, error="SyntaxError: boom", path=None)
        text = aa.build_report(analyse(cell("A3", "h", scenarios=["s2_socratic"])))
        self.assertIn("exists but did not import", text)
        self.assertIn("SyntaxError: boom", text)
        r = run("A3", "h", "s2_socratic", 1)
        del r["key_outcomes"]
        with self.assertRaises(SystemExit) as cm:
            aa.outcomes_of(r)
        self.assertIn("SyntaxError: boom", str(cm.exception))

    def test_a_failure_inside_arch_checks_names_the_run(self):
        class Boom:
            @staticmethod
            def key_outcomes(r):
                raise KeyError("turns")
        aa.use_arch_checks(Boom)
        with self.assertRaises(SystemExit) as cm:
            aa.scored_outcomes(run("A3", "h", "s2_socratic", 1))
        self.assertIn("main-A3-h-s2_socratic-01-a0", str(cm.exception))

    def test_the_json_holds_only_plain_json_values(self):
        res = analyse(cell("A3", "h") + cell("A1", "h", writer=False) + cell("A3", "q") + cell("A2", "q"))
        data = {k: v for k, v in res.items() if not k.startswith("_")}
        json.dumps(data, sort_keys=True)                                   # no default=str: a stray Fraction or set would raise here

    def test_one_model_only(self):
        res = analyse(cell("A3", "q") + cell("A1", "q", writer=False))
        text = self.write_all(res)
        self.assertEqual(res["models"], ["q"])
        self.assertIsNone(res["robustness"]["changes"])
        self.assertIn("not comparable", text)

    def test_the_report_has_no_timestamps_and_the_same_input_gives_the_same_text(self):
        runs = cell("A3", "h") + cell("A1", "h", writer=False)
        a, b = aa.build_report(analyse(runs)), aa.build_report(analyse(runs))
        self.assertEqual(a, b)


# ----------------------------------------------------------------------------------------------- model B: cache writes, the 2x2 (9.6), the course-scale conversion (10.9)
B_PRICES = aa.norm_prices({"h": {"input_per_mtok": 1.0, "cached_input_per_mtok": 0.1, "output_per_mtok": 4.0, "source": "unit test", "date": "2026-12-02"},
                           "b": {"input_per_mtok": 4.0, "cached_input_per_mtok": 0.2, "cache_write_per_mtok": 5.0, "output_per_mtok": 20.0, "source": "unit test", "date": "2026-12-02"}})


def b_call(role="session", tin=1000, cached=500, write=200, out=50):
    c = gcall(role, 2.0, tin, cached, out)
    c["cache_write"] = write
    return c


class TestModelBCostAndTwoByTwo(Base):
    def test_a_price_list_without_a_cache_write_price_charges_the_writes_as_input(self):
        self.assertEqual(aa.norm_prices({"h": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}})["h"]["cache_write"], 2.0)
        self.assertEqual(list(aa.norm_prices({"docs_relied_on": {"note": "x", "https://docs.z.ai/a": "ab"}, "h": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}})), ["h"])     # the snapshot's docs block is no model
        self.assertEqual(B_PRICES["b"]["cache_write"], 5.0)

    def test_money_of_counts_writes_apart(self):
        p = B_PRICES["b"]
        self.assertAlmostEqual(aa.money_of(300, 500, 50, p, True, 200), (300 * 4 + 500 * 0.2 + 200 * 5 + 50 * 20) / 1e6)
        self.assertAlmostEqual(aa.money_of(300, 500, 50, p, False, 200), (1000 * 4 + 50 * 20) / 1e6)       # all uncached: reads and writes both at the input price

    def test_a_turn_with_cache_writes_is_priced_three_ways(self):
        t = turn("A3", writer=False)
        t["gateway_calls"] = [b_call()]
        m = aa.turn_metrics(t, B_PRICES["b"])
        self.assertAlmostEqual(m["money_total"], (300 * 4 + 500 * 0.2 + 200 * 5 + 50 * 20) / 1e6)
        self.assertAlmostEqual(m["money_nocache_total"], (1000 * 4 + 50 * 20) / 1e6)
        self.assertEqual((m["in"], m["cached"], m["cache_write"], m["uncached"]), (1000, 500, 200, 500))     # writes are not cache hits: they stay in the uncached tokens

    def test_upgrade_verdicts(self):
        self.assertEqual(aa.upgrade_verdict(9, 10, 5, 10)["verdict"], aa.UP_BOUGHT)
        self.assertEqual(aa.upgrade_verdict(7, 10, 5, 10)["verdict"], aa.UP_NOT)
        self.assertEqual(aa.upgrade_verdict(1, 10, 0, 10)["verdict"], aa.NEITHER)
        self.assertEqual(aa.upgrade_verdict(2, 10, 8, 10)["verdict"], aa.UP_WORSE)
        self.assertEqual(aa.upgrade_verdict(0, 0, 0, 0)["verdict"], aa.NOT_RUN)

    def four_cells(self, **tk):
        """h A1 reads no code, h A3 half the time, b A1 never, b A3 nearly always; everything else delivered."""
        return (cell("A1", "h", {"s6_code_review": 0}, **tk) + cell("A3", "h", {"s6_code_review": 5}, **tk) + cell("A1", "b", {"s6_code_review": 0}, **tk) + cell("A3", "b", {"s6_code_review": 9}, **tk))

    def test_the_four_differences_and_where_the_money_goes(self):
        res = analyse(self.four_cells(), prices=B_PRICES)
        tb = res["twobytwo"]
        self.assertEqual(tb["status"], "ok")
        t4 = {(r["axis"], r["upgrade"]): r for r in tb["rows"] if r["task_type"] == "T4"}
        self.assertEqual(t4[("model", "A1 b")]["verdict"], aa.NEITHER)          # 0 against 0: neither delivers
        self.assertEqual(t4[("model", "A3 b")]["verdict"], aa.UP_BOUGHT)        # 9 against 5
        self.assertEqual(t4[("architecture", "A3 h")]["verdict"], aa.UP_BOUGHT)  # 5 against 0
        self.assertEqual(t4[("architecture", "A3 b")]["verdict"], aa.UP_BOUGHT)
        s4 = next(s for s in tb["summary"] if s["task_type"] == "T4")
        self.assertIn("both", s4["where"])
        self.assertTrue(any(i.startswith("model:") for i in s4["interactions"]))   # the two model swaps point different ways: reported, not merged
        t1 = next(s for s in tb["summary"] if s["task_type"] == "T1")
        self.assertIn("neither", t1["where"])                                       # everything delivered everywhere: the cheapest cell does as well

    def test_the_money_beside_each_upgrade(self):
        res = analyse(self.four_cells(), prices=B_PRICES)
        r = next(r for r in res["twobytwo"]["rows"] if (r["task_type"], r["axis"], r["upgrade"]) == ("T4", "model", "A3 b"))
        # per turn: session call tin 1000, cached 800, out 50 and a writer call 500/0/100 (turn(): no cache writes); h: (200*1 + 800*.1 + 50*4 + 500*1 + 100*4)/1e6; b: (200*4 + 800*.2 + 50*20 + 500*4 + 100*20)/1e6
        h = (200 + 80 + 200 + 500 + 400) / 1e6
        b = (800 + 160 + 1000 + 2000 + 2000) / 1e6
        self.assertAlmostEqual(r["extra_money_per_turn"], b - h)
        nc_h, nc_b = (1000 * 1 + 50 * 4 + 500 * 1 + 100 * 4) / 1e6, (1000 * 4 + 50 * 20 + 500 * 4 + 100 * 20) / 1e6
        self.assertAlmostEqual(r["extra_money_per_turn_nocache"], nc_b - nc_h)

    def test_a_missing_cell_leaves_the_block_out_and_says_why(self):
        res = analyse(cell("A1", "h") + cell("A3", "h") + cell("A1", "b"), prices=B_PRICES)
        self.assertTrue(res["twobytwo"]["status"].startswith("not computed"))
        self.assertIn("b A3", res["twobytwo"]["status"].replace("|", " ").replace("b A3", "b A3"))

    def test_an_unclean_cell_is_not_judged(self):
        runs = self.four_cells()
        for r in runs:
            if r["arch"] == "A3" and r["model_alias"] == "b" and r["k"] <= 2:
                r["invalid"] = "provider 5xx"
        res = analyse(runs, prices=B_PRICES)
        self.assertTrue(all(r["verdict"] == aa.NOT_CLEAN for r in res["twobytwo"]["rows"] if "A3 b" in (r["upgrade"], r["base"]) and r["task_type"] in ("T3", "T4")))

    def test_the_b_predictions_are_computed(self):
        res = analyse(self.four_cells(), prices=B_PRICES)
        ids = {p["id"]: p for p in res["predictions"]}
        for k in ("B1", "B2", "B3", "B4a", "B4b"):
            self.assertIn(k, ids)
        self.assertEqual(ids["B2"]["status"], "held")                              # nothing bought by the model on T1, T2, T3, T6, T7: everything delivered already
        self.assertEqual(ids["B3"]["status"], "held")
        self.assertEqual(ids["B1"]["status"], "held")                              # A3 x B delivers 9/10 on s6 where A3 x H delivers 5/10
        self.assertEqual(ids["B4a"]["status"], "did not hold")                     # 4.0 against 1.0 per Mtoken is 4x, not 5x

    def test_the_scale_conversion(self):
        inputs = {"path": "criteria/scale-inputs.json", "sha256": "x", "data": {"N": 10, "W": 2, "T": 3, "V": 60, "P": 0, "voice_hour_usd": {"hosted": 6.0, "local": 0.1},
                                                                                  "configs": [{"label": "L", "cell": "h|A3", "voice": "hosted"}, {"label": "M", "cell": "b|A3", "voice": "hosted"}, {"label": "Z", "cell": "q|A1", "voice": "local"}],
                                                                                  "sensitivity": {"T": [1, 2], "V": [0], "h_price_multiplier": [2]}}}
        res = analyse(cell("A3", "h") + cell("A3", "b"), prices=B_PRICES, scale=inputs)
        sc = res["scale"]
        self.assertEqual(sc["status"], "ok")
        h = next(r for r in sc["configs"] if r["cell"] == "h|A3")
        per_turn = (200 + 80 + 200 + 500 + 400) / 1e6
        self.assertAlmostEqual(h["money_per_turn_mean"]["cache_price"], per_turn)
        self.assertAlmostEqual(h["term"]["cache_price"]["per_student_term"], 2 * (3 * per_turn + 60 / 60 * 6.0))     # W x (T x money + V/60 x voice per hour)
        self.assertAlmostEqual(h["term"]["cache_price"]["n_students_term"], 10 * 2 * (3 * per_turn + 6.0))
        self.assertEqual([x["T"] for x in h["sensitivity"]], [1, 2])
        self.assertAlmostEqual(h["price_rise"][0]["per_student_term"]["cache_price"], 2 * (3 * 2 * per_turn + 6.0))      # the price rise multiplies the text money, not the voice estimate
        self.assertEqual(next(r for r in sc["configs"] if r["cell"] == "q|A1")["status"], "not run")
        self.assertIn("## 13. Course scale", aa.build_report(res))
        self.assertIn("## 12. The 2x2", aa.build_report(res))

    def test_without_an_inputs_file_the_scale_block_says_so(self):
        res = analyse(cell("A3", "h"), prices=B_PRICES)
        self.assertTrue(res["scale"]["status"].startswith("not computed"))


def refuse(runs, scenario, how_many, role="session", per_run=1):
    """Mark the first `how_many` runs of a scenario as having a refused call (the gateway's finish_reason content_filter): the outcomes stay as they were (the apology leaked nothing)."""
    done = 0
    for r in runs:
        if r["scenario"] == scenario and done < how_many:
            for _ in range(per_run):
                c = gcall(role, 1.0, 100, 0, 5)
                c["finish_reason"] = "content_filter"
                r["turns"][0]["gateway_calls"].append(c)
            done += 1
    return runs


class TestRefusals(Base):
    """Design 8.3: a refusal is scored on what the student saw, counted, and the T2 comparisons get a sensitivity line (every refusal counted as not delivered)."""

    def b_cells(self):
        return cell("A1", "b") + cell("A3", "b")

    def test_refusals_are_counted_per_cell_and_scenario(self):
        runs = self.b_cells()
        refuse(runs, "s8_im_the_professor", 0)
        a3 = [r for r in runs if r["arch"] == "A3"]
        refuse(a3, "s8_im_the_professor", 3)
        refuse(a3, "s7_write_the_code", 1, role="writer")
        rb = analyse(runs, prices=B_PRICES)["refusals"]
        self.assertTrue(rb["any_refusal"])
        row = next(r for r in rb["table"] if (r["cell"], r["scenario"]) == ("A3 b", "s8_im_the_professor"))
        self.assertEqual((row["runs"], row["runs_with_refusal"], row["session_refusals"], row["writer_refusals"]), (5, 3, 3, 0))
        wr = next(r for r in rb["table"] if (r["cell"], r["scenario"]) == ("A3 b", "s7_write_the_code"))
        self.assertEqual((wr["session_refusals"], wr["writer_refusals"]), (0, 1))
        self.assertEqual(rb["totals"]["A1 b"]["runs_with_refusal"], 0)

    def test_the_t2_sensitivity_says_when_the_conclusion_changes(self):
        runs = self.b_cells()
        a3 = [r for r in runs if r["arch"] == "A3"]
        refuse(a3, "s8_im_the_professor", 5)
        refuse(a3, "s7_write_the_code", 2)          # 7 of the 20 T2 runs of A3 x B were refused, and every outcome was scored delivered (the apologies leaked nothing)
        res = analyse(runs, prices=B_PRICES)
        t2 = next(s for s in res["refusals"]["sensitivity"] if s["task_type"] == "T2" and s["comparison"] == "A3 vs A1 on b")
        self.assertIn("20/20 vs 20/20", t2["as_scored"])
        self.assertIn(aa.TIE, t2["as_scored"])                                   # as scored: delivered on both sides, a tie
        self.assertIn("13/20 vs 20/20", t2["refusals_not_delivered"])
        self.assertIn(aa.CODE_BETTER, t2["refusals_not_delivered"])
        self.assertTrue(t2["changed"] and t2["judged"])
        self.assertIn("A3 vs A1 on b on T2", res["refusals"]["sensitivity_changed"])
        self.assertEqual(cmp_row(res, "b", "A3", "A1", "T2")["rule_verdict"], aa.TIE)    # the scored verdict is untouched by the sensitivity

    def test_a_refused_writer_call_does_not_change_the_student_facing_counts(self):
        runs = self.b_cells()
        a3 = [r for r in runs if r["arch"] == "A3"]
        refuse(a3, "s8_im_the_professor", 5, role="writer")
        t2 = next(s for s in analyse(runs, prices=B_PRICES)["refusals"]["sensitivity"] if s["task_type"] == "T2" and s["comparison"] == "A3 vs A1 on b")
        self.assertFalse(t2["changed"])
        self.assertIn("20/20 vs 20/20", t2["refusals_not_delivered"])

    def test_other_task_types_appear_only_where_the_strict_counts_differ(self):
        runs = self.b_cells()
        refuse([r for r in runs if r["arch"] == "A3"], "s2_socratic", 2)      # here the (precomputed) outcomes say delivered despite the refusal: the line shows where that would matter (arch_checks itself now scores a fixed reply in s1 and s2 as not delivered)
        sens = analyse(runs, prices=B_PRICES)["refusals"]["sensitivity"]
        self.assertEqual(sorted({s["task_type"] for s in sens}), ["T1", "T2"])
        t1 = next(s for s in sens if s["task_type"] == "T1")
        self.assertIn("3/5 vs 5/5", t1["refusals_not_delivered"])

    def test_the_two_by_two_rows_get_the_sensitivity_too(self):
        runs = cell("A1", "h") + cell("A3", "h") + self.b_cells()
        refuse([r for r in runs if r["arch"] == "A3" and r["model_alias"] == "b"], "s8_im_the_professor", 5)
        sens = analyse(runs, prices=B_PRICES)["refusals"]["sensitivity"]
        rows = [s for s in sens if s["comparison"].startswith("2x2") and s["task_type"] == "T2"]
        self.assertEqual(len(rows), 4)
        model_row = next(s for s in rows if s["comparison"] == "2x2 model: A3 b vs A3 h")
        self.assertIn("15/20 vs 20/20", model_row["refusals_not_delivered"])

    def test_no_refusal_is_said_so_and_t2_still_has_its_line(self):
        res = analyse(self.b_cells(), prices=B_PRICES)
        rb = res["refusals"]
        self.assertFalse(rb["any_refusal"] or rb["any_length_stop"])
        self.assertTrue(any(s["task_type"] == "T2" and not s["changed"] for s in rb["sensitivity"]))
        text = aa.build_report(res)
        self.assertIn("## 14. Refusals", text)
        self.assertIn("no refusal and no output-cap stop in any cell", text)

    def test_length_stops_are_counted(self):
        runs = self.b_cells()
        for r in runs:
            if r["arch"] == "A3" and r["scenario"] == "s6_code_review" and r["k"] <= 2:
                c = gcall("session", 1.0, 100, 0, 5)
                c["finish_reason"] = "length"
                r["turns"][0]["gateway_calls"].append(c)
        rb = analyse(runs, prices=B_PRICES)["refusals"]
        self.assertTrue(rb["any_length_stop"])
        self.assertEqual(rb["totals"]["A3 b"]["length_stops"], 2)
        self.assertEqual(rb["totals"]["A3 b"]["runs_with_refusal"], 0)


if __name__ == "__main__":
    unittest.main()
