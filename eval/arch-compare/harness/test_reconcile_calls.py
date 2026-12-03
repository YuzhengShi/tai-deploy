"""Tests of reconcile_calls.py (no stack needed).

  cd eval/arch-compare/harness && python3 -B -m unittest test_reconcile_calls
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reconcile_calls as rc  # noqa: E402

PRICES = {"b": {"input_per_mtok": 2.0, "cached_input_per_mtok": 0.2, "output_per_mtok": 8.0}}


def call(cid, role, ts, inp, out, cached=0, event="ok", alias="b"):
    return {"call_id": cid, "role": role, "ts": ts, "in": inp, "cached": cached, "out": out, "event": event, "alias": alias if role == "session" else alias + "-writer"}


def turn(t_send, calls):
    return {"t_send": t_send, "gateway_calls": calls}


def run(arch, scenario, k, started, ended, turns, alias="b", attempt=0):
    return {"model_alias": alias, "arch": arch, "scenario": scenario, "k": k, "attempt": attempt, "started_utc": started, "ended_utc": ended, "turns": turns}


S_A, W_A1, W_A2 = call("s_a", "session", 1005.0, 1000, 50), call("w_a1", "writer", 1006.0, 200, 20), call("w_a2", "writer", 1012.0, 120, 10)
W_STRAY = call("w_stray", "writer", 1019.8, 150, 15)
S_B1, W_B1, S_B2, W_B2 = call("s_b1", "session", 1025.0, 1100, 60), call("w_b1", "writer", 1026.9, 300, 30), call("s_b2", "session", 1030.0, 1200, 70), call("w_b2", "writer", 1031.0, 220, 22)
S_C, W_C, GHOST = call("s_c", "session", 1045.0, 500, 40), call("w_c", "writer", 1046.0, 100, 9), call("ghost", "writer", 1047.0, 77, 7)

# (the instants are small epoch numbers: 1000 s after 1970-01-01T00:00:00Z is 00:16:40, so the records' own ISO strings agree with the calls' ts)
RUNS = [
    run("A3", "s6_code_review", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [S_A, W_A1])]),                       # its late writer call W_A2 is in no record
    run("A3", "s6_code_review", 2, "1970-01-01T00:16:59Z", "1970-01-01T00:17:15Z", [turn(1020.0, [W_STRAY, S_B1, W_B1]), turn(1027.0, [W_B1, S_B2, W_B2])]),    # W_STRAY belongs to the run before; W_B1 is in both turns
    run("A1", "s6_code_review", 1, "1970-01-01T00:17:20Z", "1970-01-01T00:17:30Z", [turn(1040.0, [S_C, W_C, GHOST])]),                                       # GHOST is not in the gateway log
]
GATEWAY = {c["call_id"]: c for c in (S_A, W_A1, W_A2, W_STRAY, S_B1, W_B1, S_B2, W_B2, S_C, W_C)}


def reconcile(runs=None, gateway=None):
    gw = dict(GATEWAY if gateway is None else gateway)
    return rc.reconcile_alias("b", list(runs or RUNS), lambda t0, t1: {k: v for k, v in gw.items() if t0 <= v["ts"] <= t1}, PRICES)


class TestClasses(unittest.TestCase):
    def setUp(self):
        self.res = reconcile()

    def test_a_call_recorded_twice_is_a_duplicate(self):
        self.assertEqual(list(self.res["duplicates"]), ["w_b1"])
        self.assertEqual([(i, ti) for i, ti, _c in self.res["duplicates"]["w_b1"]], [(1, 0), (1, 1)])

    def test_a_call_of_the_log_that_no_record_holds_is_missed_and_goes_to_the_run_in_progress(self):
        self.assertEqual([(cid, i) for cid, i, _row in self.res["missed"]], [("w_a2", 0)])

    def test_a_writer_call_before_the_first_session_call_of_a_first_turn_belongs_to_the_run_before(self):
        self.assertEqual([(cid, i, j) for cid, i, j, _c in self.res["cross"]], [("w_stray", 1, 0)])

    def test_a_recorded_call_the_log_does_not_hold(self):
        self.assertEqual([(cid, i) for cid, i, _c in self.res["not_in_log"]], [("ghost", 2)])

    def test_the_first_turn_of_the_first_run_has_no_run_before_it(self):
        early = call("w_early", "writer", 999.9, 10, 1)
        runs = [run("A3", "s6_code_review", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [early, S_A])])]
        res = reconcile(runs, {"w_early": early, "s_a": S_A})
        self.assertEqual(res["cross"], [])

    def test_a_writer_call_after_a_session_call_in_a_first_turn_is_that_turns_own(self):
        runs = [RUNS[0], run("A3", "s6_code_review", 2, "1970-01-01T00:16:59Z", "1970-01-01T00:17:15Z", [turn(1020.0, [S_B1, W_B1])])]
        res = reconcile(runs, {c["call_id"]: c for c in (S_A, W_A1, W_A2, S_B1, W_B1)})
        self.assertEqual(res["cross"], [])


class TestNet(unittest.TestCase):
    def test_per_cell_net_is_records_minus_the_gateway_with_each_call_given_to_its_run(self):
        res = reconcile()
        a3, a1 = res["cells"][("b", "A3")], res["cells"][("b", "A1")]
        # A3: the records hold 8 occurrences (the duplicate counted twice, the stray in run 2) and miss W_A2; the truth is 8 calls (W_STRAY moves to run 1, W_A2 is added): the calls cancel
        self.assertEqual((a3["records"]["calls"], a3["truth"]["calls"], a3["net"]["calls"]), (8, 8, 0))
        self.assertEqual(a3["net"]["in"], W_B1["in"] - W_A2["in"])          # the duplicate adds its tokens, the missed call takes its own away
        self.assertEqual(a3["net"]["out"], W_B1["out"] - W_A2["out"])
        self.assertEqual((a1["records"]["calls"], a1["truth"]["calls"], a1["net"]["calls"]), (3, 2, 1))     # the ghost
        self.assertEqual(a1["net"]["in"], GHOST["in"])

    def test_money_follows_the_list_price(self):
        res = reconcile()
        net = res["cells"][("b", "A3")]["net"]
        expect = (W_B1["in"] * 2.0 + W_B1["out"] * 8.0 - W_A2["in"] * 2.0 - W_A2["out"] * 8.0) / 1e6
        self.assertAlmostEqual(net["usd"], expect)

    def test_a_clean_file_has_no_difference(self):
        runs = [run("A3", "s6_code_review", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [S_A, W_A1])])]
        res = reconcile(runs, {"s_a": S_A, "w_a1": W_A1})
        self.assertEqual((res["duplicates"], res["missed"], res["cross"], res["not_in_log"]), ({}, [], [], []))
        self.assertEqual({k: v for k, v in res["cells"][("b", "A3")]["net"].items()}, {"calls": 0, "in": 0, "cached": 0, "out": 0, "usd": 0.0})

    def test_failed_calls_count_as_calls_without_money(self):
        failed = call("f1", "session", 1003.0, None, None, event="fail")
        runs = [run("A3", "s6_code_review", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [failed, S_A])])]
        res = reconcile(runs, {"f1": failed, "s_a": S_A})
        self.assertEqual(res["cells"][("b", "A3")]["records"]["calls"], 2)
        self.assertEqual(res["cells"][("b", "A3")]["net"]["calls"], 0)


class TestReport(unittest.TestCase):
    def test_text_lists_the_three_kinds_and_the_net(self):
        out = rc.text([reconcile()])
        self.assertIn("DUPLICATE 1 call_id(s) recorded more than once (surplus 1 calls)", out)
        self.assertIn("w_b1 writer in 300, out 30: A3 s6_code_review k2 turn 1; A3 s6_code_review k2 turn 2", out)
        self.assertIn("MISSED 1 call(s)", out)
        self.assertIn("w_a2 writer in 120, out 10", out)
        self.assertIn("recorded in A3 s6_code_review k2 turn 1, belongs to A3 s6_code_review k1", out)
        self.assertIn("NOT IN LOG 1 recorded call(s)", out)
        self.assertIn("NET of the model: +1 calls", out)
        self.assertIn("LIST-PRICE ESTIMATE", out)

    def test_main_reads_files_and_writes_the_report(self):
        with tempfile.TemporaryDirectory() as d:
            res, gw, pr, out = (os.path.join(d, n) for n in ("r.jsonl", "g.jsonl", "p.json", "o.txt"))
            with open(res, "w", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "env", "model_alias": "b"}) + "\n")
                for r in RUNS:
                    f.write(json.dumps(r) + "\n")
            with open(gw, "w", encoding="utf-8") as f:
                f.write(json.dumps({"event": "request", "ts": 1001.0}) + "\n")
                for c in GATEWAY.values():
                    f.write(json.dumps(c) + "\n")
                f.write(json.dumps(call("late", "writer", 99999.0, 1, 1)) + "\n")              # far outside the window: not counted
            with open(pr, "w", encoding="utf-8") as f:
                json.dump(PRICES, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(rc.main([res, "--gateway", gw, "--prices", pr, "--out", out]), 0)
            self.assertIn("the gateway log holds 10 calls", buf.getvalue())
            with open(out, encoding="utf-8") as f:
                self.assertIn("MISSED 1", f.read())

    def test_main_with_no_runs(self):
        with tempfile.TemporaryDirectory() as d:
            res = os.path.join(d, "r.jsonl")
            with open(res, "w", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "env", "model_alias": "b"}) + "\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(rc.main([res]), 1)


if __name__ == "__main__":
    unittest.main()
