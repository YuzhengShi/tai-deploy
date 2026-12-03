"""Tests of pilot_summary.py's enrichment from the gateway log. Run from eval/arch-compare/harness: python3 -m unittest test_pilot_summary."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_summary as ps  # noqa: E402


class TestEnrich(unittest.TestCase):
    def gateway(self, rows):
        path = tempfile.mktemp()
        with open(path, "w", encoding="utf-8") as f:
            f.write("not json\n")
            for r in rows:
                f.write(json.dumps(r) + "\n")
        return path

    def test_the_two_missing_fields_are_filled_from_the_gateway_log_by_call_id(self):
        idx = ps.gateway_index(self.gateway([
            {"event": "request", "call_id": "c1", "replay": {"assistant": 1, "with_reasoning": 1, "mode": "keep"}},
            {"event": "ok", "call_id": "c1", "reasoning_chars": 120},
            {"event": "ok", "call_id": "c2", "reasoning_chars": 0},
            {"event": "request", "call_id": "c3"},                                   # no replay field: nothing to fill
            {"event": "ok", "alias": "x"},                                           # no call_id: skipped
        ]))
        runs = [{"turns": [{"gateway_calls": [{"event": "ok", "call_id": "c1"}, {"event": "ok", "call_id": "c2", "reasoning_chars": 7}, {"event": "fail", "call_id": "c1"}],
                            "gateway_requests": [{"call_id": "c1"}, {"call_id": "c3"}, {"call_id": "c1", "replay": {"assistant": 0}}]}]}]
        self.assertEqual(ps.enrich(runs, idx), 2)
        calls, reqs = runs[0]["turns"][0]["gateway_calls"], runs[0]["turns"][0]["gateway_requests"]
        self.assertEqual(calls[0]["reasoning_chars"], 120)
        self.assertEqual(calls[1]["reasoning_chars"], 7)                             # a value the record has is never replaced
        self.assertNotIn("reasoning_chars", calls[2])                                # only answered calls
        self.assertEqual(reqs[0]["replay"]["with_reasoning"], 1)
        self.assertNotIn("replay", reqs[1])
        self.assertEqual(reqs[2]["replay"], {"assistant": 0})

    def test_a_zero_is_a_measurement(self):
        idx = ps.gateway_index(self.gateway([{"event": "ok", "call_id": "z", "reasoning_chars": 0}]))
        runs = [{"turns": [{"gateway_calls": [{"event": "ok", "call_id": "z"}], "gateway_requests": []}]}]
        self.assertEqual(ps.enrich(runs, idx), 1)
        self.assertEqual(runs[0]["turns"][0]["gateway_calls"][0]["reasoning_chars"], 0)


if __name__ == "__main__":
    unittest.main()
