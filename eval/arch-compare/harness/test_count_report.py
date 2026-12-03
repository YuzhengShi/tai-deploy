"""Tests of count_report.py (the numbers of a counted segment). Run from eval/arch-compare/harness: python3 -m unittest test_count_report."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import count_report as cr  # noqa: E402


def call(role, event="ok", i=100, o=10, cached=0):
    return {"role": role, "event": event, "in": i, "out": o, "cached": cached}


def run(model="h", arch="A1", start="2026-12-03T02:00:00Z", end="2026-12-03T02:01:00Z", calls=(), invalid=None, halted=False, cost=0.01):
    return {"model_alias": model, "arch": arch, "scenario": "s1_intro", "k": 1, "invalid": invalid, "halted": halted, "started_utc": start, "ended_utc": end, "cost_usd_list": cost,
            "turns": [{"gateway_calls": list(calls)}]}


class TestSegment(unittest.TestCase):
    def files(self, rows, gateway=()):
        d = tempfile.mkdtemp()
        res, gw = os.path.join(d, "r.jsonl"), os.path.join(d, "g.jsonl")
        with open(res, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "env", "model": "h"}) + "\n\n")
            for r in rows:
                f.write(json.dumps(r) + "\n")
        with open(gw, "w", encoding="utf-8") as f:
            f.write("not json\n")
            for r in gateway:
                f.write(json.dumps(r) + "\n")
        return res, gw

    def test_calls_tokens_attempts_and_time_are_summed_for_one_model_only(self):
        rows = [run(calls=[call("session", i=1000, o=50, cached=400), call("writer", i=200, o=20), call("session", event="fail")], end="2026-12-03T02:01:30Z"),
                run(arch="A3", start="2026-12-03T02:02:00Z", end="2026-12-03T02:05:00Z", calls=[call("session"), call("other", i=1, o=1)], invalid="gateway fail 500", cost=0.02),
                run(start="2026-12-03T02:06:00Z", end="2026-12-03T02:07:00Z", calls=[call("writer")], invalid="HALT: z.ai answered 429", halted=True),
                run(model="b", calls=[call("session")] * 9)]                                 # another model's runs are not in the segment
        res, gw = self.files(rows)
        seg = cr.segment(cr.load_results(res, "h"))
        self.assertEqual((seg["attempts"], seg["valid"], seg["invalid"], seg["halted"]), (3, 1, 2, 1))
        self.assertEqual(seg["calls"], {"session": 3, "writer": 2, "other": 1})
        self.assertEqual((seg["answered"], seg["failed"]), (5, 1))
        self.assertEqual((seg["in"], seg["cached"], seg["out"]), (1000 + 200 + 100 + 1 + 100, 400, 50 + 20 + 10 + 1 + 10))      # the failed call carries no tokens; run 1: 1000+200, run 2: 100+1, run 3: 100
        self.assertAlmostEqual(seg["cost"], 0.01 + 0.02 + 0.01)
        self.assertEqual((seg["first"], seg["last"]), ("2026-12-03T02:00:00Z", "2026-12-03T02:07:00Z"))
        self.assertEqual(seg["cells"], {"A1 h": 2, "A3 h": 1})

    def test_the_gateway_log_is_counted_in_the_same_window_for_the_models_two_aliases(self):
        t = cr.epoch("2026-12-03T02:00:30Z")
        gateway = [{"event": "ok", "alias": "h", "ts": t}, {"event": "ok", "alias": "h-writer", "ts": t + 1}, {"event": "fail", "alias": "h", "ts": t + 2},
                   {"event": "request", "alias": "h", "ts": t},                              # a request line is not a call
                   {"event": "ok", "alias": "b", "ts": t},                                    # another model
                   {"event": "ok", "alias": "h", "ts": cr.epoch("2026-12-03T05:00:00Z")}]     # outside the window
        res, gw = self.files([run(calls=[call("session")])], gateway)
        self.assertEqual(cr.gateway_calls(gw, "h", "2026-12-03T02:00:00Z", "2026-12-03T02:01:00Z"), 3)
        self.assertIsNone(cr.gateway_calls(gw + ".none", "h", "2026-12-03T02:00:00Z", "2026-12-03T02:01:00Z"))

    def test_main_prints_the_numbers_and_writes_the_gate_file(self):
        res, gw = self.files([run(calls=[call("session"), call("writer")])], [{"event": "ok", "alias": "h", "ts": cr.epoch("2026-12-03T02:00:10Z")}])
        gate = os.path.join(os.path.dirname(res), "gate.txt")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cr.main(["h", "--results", res, "--gateway", gw, "--write", gate])
        self.assertEqual(code, 0)
        for part in ("COUNTED SEGMENT: model h", "MODEL CALLS SENT: 2", "session 1, writer 1", "gateway log, same aliases and window: 1 calls", "LIST-PRICE", "list-price estimate"):
            self.assertIn(part.lower(), out.getvalue().lower(), part)
        with open(gate, encoding="utf-8") as f:
            self.assertIn("MODEL CALLS SENT: 2", f.read())

    def test_no_attempts_is_said_and_writes_nothing(self):
        res, gw = self.files([])
        gate = os.path.join(os.path.dirname(res), "gate.txt")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cr.main(["h", "--results", res, "--gateway", gw, "--write", gate])
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(gate))
        self.assertIn("no counted attempts", out.getvalue())


if __name__ == "__main__":
    unittest.main()
