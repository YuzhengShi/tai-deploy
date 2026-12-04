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


def call(cid, role, ts, inp, out, cached=0, event="ok", alias="b", sec=None):
    c = {"call_id": cid, "role": role, "ts": ts, "in": inp, "cached": cached, "out": out, "event": event, "alias": alias if role == "session" else alias + "-writer"}
    if sec is not None:
        c["seconds"] = sec                   # (the call began at ts - sec: ts is when it finished)
    return c


def turn(t_send, calls, requests=None, seconds=None):
    t = {"t_send": t_send, "gateway_calls": calls}
    if requests is not None:
        t["gateway_requests"] = requests
    if seconds is not None:
        t["seconds"] = seconds
    return t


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


class TestOtherAliases(unittest.TestCase):
    """Tier 2: the a2b block (alias b) ran between a2h and long_h (alias h), so the window of h held the calls of b; the first version counted them as h's missed calls."""

    def test_rows_of_another_alias_in_the_window_are_not_this_aliass_calls(self):
        other = [call("o_s", "session", 1010.0, 900, 40, alias="h"), call("o_w", "writer", 1011.0, 150, 12, alias="h"), call("o_f", "session", 1013.0, 800, 0, event="fail", alias="bmax")]
        gw = dict(GATEWAY)
        gw.update({c["call_id"]: c for c in other})
        res = reconcile(gateway=gw)
        base = reconcile()
        self.assertEqual(res["gateway_calls"], len(GATEWAY))
        self.assertEqual([cid for cid, _i, _row in res["missed"]], [cid for cid, _i, _row in base["missed"]])
        self.assertEqual(res["cells"][("b", "A3")]["net"], base["cells"][("b", "A3")]["net"])
        self.assertEqual(sorted(res["gateway"]), sorted(GATEWAY))

    def test_the_writer_alias_of_the_same_alias_still_counts(self):
        res = reconcile()
        self.assertIn("w_a2", res["gateway"])                       # b-writer
        self.assertIn("s_a", res["gateway"])                        # b

    def test_the_other_alias_is_reconciled_on_its_own_records(self):
        h_runs = [run("A2", "s1_intro", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [call("h_s", "session", 1005.0, 700, 30, alias="h"), call("h_w", "writer", 1006.0, 100, 9, alias="h")])], alias="h")]
        gw = dict(GATEWAY)
        gw.update({c["call_id"]: c for c in h_runs[0]["turns"][0]["gateway_calls"]})
        res = rc.reconcile_alias("h", h_runs, lambda t0, t1: {k: v for k, v in gw.items() if t0 <= v["ts"] <= t1}, {"h": PRICES["b"]})
        self.assertEqual(sorted(res["gateway"]), ["h_s", "h_w"])
        self.assertEqual(res["missed"], [])
        self.assertEqual(res["cells"][("h", "A2")]["net"]["calls"], 0)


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


def request(cid, ts, msgs=1028, role="session", n_messages=2):
    return {"call_id": cid, "ts": ts, "role": role, "system_bytes": 52205, "tools_bytes": 46974, "messages_bytes": msgs, "n_messages": n_messages, "n_tools": 32}


def reconcile_rows(alias, runs, rows):
    gw = {c["call_id"]: c for c in rows}
    return rc.reconcile_alias(alias, runs, lambda t0, t1: {k: v for k, v in gw.items() if t0 <= v["ts"] <= t1}, PRICES)


class TestCrossTurn(unittest.TestCase):
    """A two-turn run: a writer call that began before the second turn's first session call began belongs to the first turn, whether or not the first turn holds it too."""

    def setUp(self):
        s1 = call("s1", "session", 1005.0, 1000, 50, sec=5.0)                 # begins 1000.0
        w1 = call("w1", "writer", 1008.0, 200, 20, sec=3.0)                   # begins 1005.0: turn 1's own
        w2 = call("w2", "writer", 1013.2, 120, 10, sec=7.2)                   # begins 1006.0, finishes after turn 1's window: recorded in turn 2 only
        w3 = call("w3", "writer", 1012.9, 130, 11, sec=6.0)                   # begins 1006.9: recorded in both turns
        s2 = call("s2", "session", 1020.0, 1100, 60, sec=6.0)                 # begins 1014.0
        w4 = call("w4", "writer", 1024.0, 210, 21, sec=3.0)                   # begins 1021.0, after s2 began: turn 2's own
        self.rows = [s1, w1, w2, w3, s2, w4]
        self.runs = [run("A3", "s9b_run_code_2turns", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:17:10Z",
                         [turn(1000.0, [s1, w1, w3], seconds=9.0), turn(1012.8, [w2, w3, s2, w4], seconds=12.0)])]
        self.res = reconcile_rows("b", self.runs, self.rows)

    def test_the_strays_are_found_with_their_flag(self):
        got = sorted((cid, i, ti, tj, dup) for cid, i, ti, tj, dup, _c in self.res["cross_turn"])
        self.assertEqual(got, [("w2", 0, 1, 0, False), ("w3", 0, 1, 0, True)])

    def test_the_owner_of_every_call_is_the_turn_it_belongs_to(self):
        o = self.res["owner"]
        self.assertEqual([o[c] for c in ("s1", "w1", "w2", "w3", "s2", "w4")], [(0, 0), (0, 0), (0, 0), (0, 0), (0, 1), (0, 1)])

    def test_a_writer_that_began_after_the_first_session_call_of_its_turn_is_not_a_stray(self):
        self.assertNotIn("w4", [x[0] for x in self.res["cross_turn"]])
        self.assertNotIn("w1", [x[0] for x in self.res["cross_turn"]])

    def test_the_run_total_changes_only_by_the_duplicate(self):
        self.assertEqual(list(self.res["duplicates"]), ["w3"])
        cell = self.res["cells"][("b", "A3")]
        self.assertEqual((cell["records"]["calls"], cell["truth"]["calls"], cell["net"]["calls"]), (7, 6, 1))        # seven occurrences of six calls: only w3 is counted twice; w2 moves between turns, not between runs

    def test_the_first_turn_of_the_first_run_has_no_turn_or_run_before_it(self):
        early = call("w0", "writer", 999.9, 10, 1, sec=0.1)
        runs = [run("A3", "s9b_run_code_2turns", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:16:55Z", [turn(1000.0, [early, call("s1", "session", 1005.0, 1000, 50, sec=5.0)])])]
        res = reconcile_rows("b", runs, [early, call("s1", "session", 1005.0, 1000, 50, sec=5.0)])
        self.assertEqual(res["cross_turn"], [])


class TestQueue(unittest.TestCase):
    """The local model has one slot: a call that begins while another runs waits until that one ends."""

    def setUp(self):
        s1 = call("s1", "session", 1010.0, 1000, 50, sec=10.0, alias="q")     # 1000 .. 1010
        w1 = call("w1", "writer", 1030.0, 200, 20, sec=20.0, alias="q")       # 1010 .. 1030
        s2 = call("s2", "session", 1040.0, 1100, 60, sec=19.0, alias="q")     # arrives 1021, waits until 1030, ends 1040
        w2 = call("w2", "writer", 1045.0, 210, 21, sec=5.0, alias="q")        # 1040 .. 1045
        self.rows = [s1, w1, s2, w2]
        self.runs = [run("A3", "s9b_run_code_2turns", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:17:30Z", [turn(1000.0, [s1, w1], seconds=10.0), turn(1020.5, [s2, w2], seconds=25.0)], alias="q")]
        self.res = reconcile_rows("q", self.runs, self.rows)

    def test_the_wait_is_the_seconds_the_call_began_before_the_other_ended(self):
        self.assertEqual(self.res["queue"], {"s2": (9.0, "w1")})
        self.assertEqual(self.res["queue_by_turn"], {(0, 1): 9.0})
        self.assertEqual(self.res["overlap"], {"n": 1, "inside": 0})

    def test_the_student_wait_less_the_queue_per_cell(self):
        w = self.res["wait_cells"][("q", "A3")]
        self.assertEqual((w["turns"], w["seconds"], w["queue"], w["queued_turns"]), (2, 35.0, 9.0, 1))

    def test_the_report_lists_the_queue_and_the_means_for_the_local_model(self):
        out = rc.text([self.res])
        self.assertIn("ONE slot, so 1 of them waited", out)
        self.assertIn("A3 s9b_run_code_2turns k1 turn 2: queued 9.0 s", out)
        self.assertIn("q   A3      2 turns | mean 17.5 s | mean queue 4.50 s (1 turns queued) | mean less queue 13.0 s", out)

    def test_a_hosted_model_gets_counts_only_unless_details_are_asked_for(self):
        hosted = reconcile_rows("b", [dict(self.runs[0], model_alias="b")], [dict(c, alias=c["alias"].replace("q", "b")) for c in self.rows])
        out = rc.text([hosted])
        self.assertIn("OVERLAP 1 session call(s) started while another call of the model was running", out)
        self.assertNotIn("queued 9.0 s", out)
        self.assertNotIn("STUDENT WAIT", out)
        self.assertIn("started while writer w1 ran; the other call ended 9.0 s after it began", rc.text([hosted], details=True))

    def test_a_call_that_lies_wholly_inside_another_is_parallel_not_a_wait(self):
        w = call("w9", "writer", 1100.0, 1, 1, sec=60.0)                      # 1040 .. 1100
        s = call("s9", "session", 1070.0, 1, 1, sec=10.0)                     # 1060 .. 1070, inside the writer
        runs = [run("A3", "s9b_run_code_2turns", 1, "1970-01-01T00:17:00Z", "1970-01-01T00:18:30Z", [turn(1040.0, [w, s], seconds=30.0)])]
        res = reconcile_rows("b", runs, [w, s])
        self.assertEqual((res["overlap"], res["queue"]), ({"n": 1, "inside": 1}, {}))


class TestResend(unittest.TestCase):
    def setUp(self):
        r1 = call("r1", "session", 1100.0, 12098, 1, sec=100.0, alias="q")    # 1000 .. 1100
        r2 = call("r2", "session", 1101.0, 12098, 0, sec=61.0, alias="q")     # 1040 .. 1101: waits 60 s behind r1
        r3 = call("r3", "session", 1105.0, 24053, 26, sec=25.0, alias="q")    # 1080 .. 1105: waits 21 s behind r2
        reqs = [request("r1", 1000.0), request("r2", 1040.0), request("r3", 1080.0)]
        self.runs = [run("A3", "s1_intro", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:18:30Z", [turn(1000.0, [r1, r2, r3], requests=reqs, seconds=105.0)], alias="q")]
        self.res = reconcile_rows("q", self.runs, [r1, r2, r3])

    def test_identical_requests_in_one_turn_are_a_resend_group(self):
        self.assertEqual(len(self.res["resends"]), 1)
        i, ti, qs = self.res["resends"][0]
        self.assertEqual((i, ti, [q["call_id"] for q in qs]), (0, 0, ["r1", "r2", "r3"]))
        self.assertEqual(self.res["resend_ids"], {"r2", "r3"})
        self.assertEqual(self.res["cells"][("q", "A3")]["resend_calls"], 2)

    def test_a_resends_wait_is_its_own_and_is_not_the_turns_queue(self):
        self.assertEqual(self.res["resend_wait"], {(0, 0): 81.0})
        self.assertEqual(self.res["queue_by_turn"], {})
        w = self.res["wait_cells"][("q", "A3")]
        self.assertEqual((w["seconds"], w["queue"]), (105.0, 0.0))

    def test_the_report_names_the_resend_and_the_call_counts_include_it(self):
        out = rc.text([self.res])
        self.assertIn("RESENT 1 turn(s) with identical session requests (2 resend(s) in all)", out)
        self.assertIn("A3 s1_intro k1 turn 1: 3 identical requests (1028 bytes of messages) at +0.0, +40.0, +80.0 s; calls: ok 100 s, ok 61 s, ok 25 s", out)
        self.assertIn("(the calls include 2 resend(s))", out)
        self.assertIn("truth    3 calls (of which 2 resent)", out)

    def test_requests_that_differ_are_not_a_resend(self):
        reqs = [request("r1", 1000.0), request("r2", 1040.0, msgs=2000, n_messages=4), request("r3", 1080.0, msgs=3000, n_messages=6)]
        runs = [run("A3", "s1_intro", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:18:30Z", [turn(1000.0, [], requests=reqs)], alias="q")]
        res = reconcile_rows("q", runs, [])
        self.assertEqual((res["resends"], res["resend_ids"]), ([], set()))

    def test_writer_requests_are_never_resends(self):
        reqs = [request("a", 1000.0, role="writer"), request("b", 1001.0, role="writer")]
        runs = [run("A3", "s1_intro", 1, "1970-01-01T00:16:40Z", "1970-01-01T00:18:30Z", [turn(1000.0, [], requests=reqs)], alias="q")]
        self.assertEqual(reconcile_rows("q", runs, [])["resends"], [])


class TestFinalValid(unittest.TestCase):
    def test_the_highest_attempt_of_each_run_and_only_when_valid(self):
        rs = [run("A3", "s1", 1, "1970-01-01T00:00:00Z", "1970-01-01T00:00:01Z", [], attempt=0), dict(run("A3", "s1", 1, "1970-01-01T00:00:00Z", "1970-01-01T00:00:01Z", [], attempt=1)),
              dict(run("A3", "s1", 2, "1970-01-01T00:00:00Z", "1970-01-01T00:00:01Z", [], attempt=0), invalid="x")]
        rs[0]["invalid"] = "first try failed"
        self.assertEqual(rc.final_valid(rs), [1])

    def test_call_start_falls_back_to_the_end_without_seconds(self):
        self.assertEqual(rc.call_start({"ts": 100.0, "seconds": 4.0}), 96.0)
        self.assertEqual(rc.call_start({"ts": 100.0}), 100.0)
        self.assertIsNone(rc.call_start({}))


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
