"""Tests of long_session_curve.py (no stack needed).

  cd eval/arch-compare/harness && python3 -B -m unittest test_long_session_curve
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import long_session_curve as lc  # noqa: E402

PRICES = {"h": {"input_per_mtok": 1.0, "cached_input_per_mtok": 0.1, "output_per_mtok": 4.0}, "b": {"input_per_mtok": 2.0, "cached_input_per_mtok": 0.2, "output_per_mtok": 8.0}}


def call(role="session", inp=1000, cached=0, out=100, event="ok"):
    return {"event": event, "role": role, "in": inp, "cached": cached, "out": out}


def turn(seconds, calls):
    return {"seconds": seconds, "gateway_calls": calls}


def run(model="h", arch="A3", k=1, attempt=0, invalid=None, turns=None, scenario="long_session", **extra):
    r = {"model_alias": model, "arch": arch, "k": k, "attempt": attempt, "invalid": invalid, "scenario": scenario, "turns": turns if turns is not None else []}
    r.update(extra)
    return r


class TestCosts(unittest.TestCase):
    def test_call_cost_is_the_runners_formula(self):
        p = PRICES["h"]
        self.assertAlmostEqual(lc.call_cost(call(inp=1000, cached=400, out=100), p), (600 * 1.0 + 400 * 0.1 + 100 * 4.0) / 1e6)
        self.assertAlmostEqual(lc.call_cost(call(inp=1000, cached=None, out=None), p), 1000 * 1.0 / 1e6)
        self.assertEqual(lc.call_cost(call(), {}), 0.0)

    def test_a_turn_counts_session_and_writer_money_and_the_context_of_the_last_session_call(self):
        t = turn(12.3, [call("session", 2000, 1000, 50), call("session", 3000, 2500, 80), call("writer", 500, 0, 20), call("session", 9, 0, 9, event="fail")])
        row = lc.turn_row(4, t, PRICES["h"])
        self.assertEqual((row["turn"], row["seconds"], row["calls"], row["session_calls"], row["context"], row["cached"], row["out"]), (4, 12.3, 3, 2, 3000, 2500, 150))
        expect = sum(lc.call_cost(c, PRICES["h"]) for c in t["gateway_calls"] if c["event"] == "ok")
        self.assertAlmostEqual(row["money"], expect)

    def test_a_turn_with_no_calls(self):
        row = lc.turn_row(1, {"seconds": None, "gateway_calls": []}, PRICES["h"])
        self.assertEqual((row["calls"], row["context"], row["money"]), (0, 0, 0))

    def test_b_and_bmax_use_the_price_of_b(self):
        self.assertEqual(lc.price_of(PRICES, "bmax"), PRICES["b"])
        self.assertEqual(lc.price_of(PRICES, "zz"), {})


class TestCurve(unittest.TestCase):
    def test_first_and_last_five_means_and_their_ratio(self):
        turns = [turn(1.0, [call(inp=1000 * (i + 1), cached=0, out=0)]) for i in range(30)]
        c = lc.curve(run(turns=turns), PRICES)
        self.assertEqual(len(c["rows"]), 30)
        first = sum(1000 * (i + 1) * 1.0 / 1e6 for i in range(5)) / 5
        last = sum(1000 * (i + 1) * 1.0 / 1e6 for i in range(25, 30)) / 5
        self.assertAlmostEqual(c["first5"], first)
        self.assertAlmostEqual(c["last5"], last)
        self.assertAlmostEqual(c["ratio"], last / first)
        self.assertAlmostEqual(c["seconds"], 30.0)

    def test_an_empty_run_has_no_ratio(self):
        c = lc.curve(run(turns=[]), PRICES)
        self.assertEqual((c["total"], c["first5"], c["last5"], c["ratio"]), (0, None, None, None))


class TestSelection(unittest.TestCase):
    def test_final_attempt_of_each_run_and_the_later_line_on_a_tie(self):
        rows = [run(attempt=0, invalid="x"), run(attempt=1), run(attempt=1, arch="A3", note="later"), run(arch="A0")]
        final = lc.final_attempts(rows)
        self.assertEqual([(r["arch"], r["attempt"]) for r in final], [("A0", 0), ("A3", 1)])
        self.assertEqual(final[1].get("note"), "later")

    def test_load_skips_env_halted_and_other_scenarios(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                for r in (run(), {"kind": "env", "scenario": "long_session"}, run(halted=True), run(scenario="s1_intro")):
                    f.write(json.dumps(r) + "\n")
                f.write("\n{not json\n")
            rows = lc.load(path)
        self.assertEqual(len(rows), 1)


class TestText(unittest.TestCase):
    def test_invalid_runs_are_printed_but_left_out_of_the_summary(self):
        good = run(arch="A3", turns=[turn(2.0, [call()]) for _ in range(6)])
        bad = run(arch="A2", invalid="the laptop slept", turns=[turn(2.0, [call()])])
        out = lc.text([good, bad], PRICES)
        self.assertIn("NOT VALID (the laptop slept)", out)
        summary = out.split("SUMMARY (valid runs only)")[1]
        self.assertIn("A3", summary)
        self.assertNotIn("A2", summary)
        self.assertIn("LIST-PRICE ESTIMATE", out)

    def test_main_prints_and_writes(self):
        with tempfile.TemporaryDirectory() as d:
            res, prices, out = (os.path.join(d, n) for n in ("r.jsonl", "p.json", "o.txt"))
            with open(res, "w", encoding="utf-8") as f:
                f.write(json.dumps(run(turns=[turn(1.5, [call()]) for _ in range(3)])) + "\n")
            with open(prices, "w", encoding="utf-8") as f:
                json.dump(PRICES, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(lc.main([res, "--prices", prices, "--out", out]), 0)
            self.assertIn("model h, A3", buf.getvalue())
            with open(out, encoding="utf-8") as f:
                self.assertIn("SUMMARY", f.read())

    def test_main_with_no_long_session_runs(self):
        with tempfile.TemporaryDirectory() as d:
            res = os.path.join(d, "r.jsonl")
            with open(res, "w", encoding="utf-8") as f:
                f.write(json.dumps(run(scenario="s1_intro")) + "\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(lc.main([res]), 1)


if __name__ == "__main__":
    unittest.main()
