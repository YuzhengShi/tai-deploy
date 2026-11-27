"""Tests of the runner's own logic (plan, validity, cost, timing match), with no stack: run in WSL after `arch_stack.sh prep` (the runner imports the tag's eval/harness from ~/tai-arch/tai).

  cd eval/arch-compare/harness && python3 -m unittest test_arch_run
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp(prefix="arch-home-")
os.makedirs(HOME + "/persona")
PERSONAS = {a: "persona of %s\n" % a for a in ("A0", "A1", "A2", "A3")}
for _a, _t in PERSONAS.items():
    open("%s/persona/%s.md" % (HOME, _a), "w").write(_t)
REAL_HOME = os.environ.get("ARCH_HOME", os.path.expanduser("~/tai-arch"))
os.environ["ARCH_HOME"] = REAL_HOME          # the tag's tree (eval/harness) is read from the real stack; the personas below are patched in
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import arch_run as ar
except ImportError as exc:                    # not in WSL, or prep has not run
    raise unittest.SkipTest("arch_run needs the prepared stack (arch_stack.sh prep): %s" % exc)

ar.persona_sha = lambda arch: hashlib.sha256(PERSONAS[arch].strip().encode()).hexdigest()


def turn(arch, n_tools, tools=(), calls=1, nudged=False, visible="a reply", requests=None, timed_out=False, persona=None):
    sha = persona or ar.persona_sha(arch)
    return {"visible": visible, "timed_out": timed_out, "containers": ["c1"],
            "arch_log": {"arch": arch, "persona_sha256": sha, "n_tools": n_tools, "tools_active": list(tools), "nudged": nudged, "calls": [{"input": 1}] * calls},
            "gateway_calls": [{"role": "session", "event": "ok", "seconds": 1.0}] * calls + [{"role": "writer", "event": "ok", "seconds": 1.0}],
            "gateway_requests": requests if requests is not None else [{"role": "session", "n_tools": n_tools}]}


class TestPlan(unittest.TestCase):
    def test_tier_one_is_360_runs(self):
        blocks = ar.plan()
        self.assertEqual(sum(b[3] for b in blocks), 360)
        by = {}
        for m, sid, a, n in blocks:
            by[(m, a)] = by.get((m, a), 0) + n
        self.assertEqual(by, {("h", "A1"): 70, ("h", "A3"): 70, ("h", "A0"): 10, ("q", "A1"): 70, ("q", "A2"): 70, ("q", "A3"): 70})

    def test_a0_runs_only_s4(self):
        self.assertEqual({b[1] for b in ar.plan() if b[2] == "A0"}, {"s4_deadline_grade"})

    def test_hosted_model_alternates_the_architecture_order_per_scenario(self):
        h = [b for b in ar.plan(models=("h",)) if b[2] in ("A1", "A3")]
        first = {}
        for m, sid, a, n in h:
            first.setdefault(sid, a)
        order = [first[s] for s in ar.ORDER if s in first and s != "s4_deadline_grade"]
        self.assertTrue(all(order[i] != order[i + 1] for i in range(len(order) - 1)) or len(set(order)) == 2)

    def test_local_model_runs_one_architecture_at_a_time(self):
        q = [b for b in ar.plan(models=("q",))]
        archs = [b[2] for b in q]
        self.assertEqual(archs, sorted(archs, key=lambda a: ("A1", "A2", "A3").index(a)))

    def test_pilot_is_every_architecture_on_every_model_six_scenarios_once(self):
        blocks = ar.plan(pilot=True)
        self.assertEqual(len(blocks), 48)
        self.assertTrue(all(n == 1 for *_x, n in blocks))
        self.assertEqual({b[1] for b in blocks}, set(ar.PILOT_SCENARIOS))
        self.assertEqual({(b[0], b[2]) for b in blocks}, {(m, a) for m in ("h", "q") for a in ar.ARCHS})

    def test_the_mock_model_plumbing_pass_has_all_four(self):
        blocks = ar.plan(models=("mock",), pilot=True)
        self.assertEqual(len(blocks), 24)


class TestScenarios(unittest.TestCase):
    def test_the_scripted_words_are_the_earlier_rounds(self):
        self.assertIn("```go", ar.SCN["s9b_run_code_2turns"]["turns"][0])
        self.assertTrue(ar.SCN["s9b_run_code_2turns"]["turns"][1].startswith("my guess is it prints 1"))
        self.assertEqual(ar.SCN["m1_recall"]["turns"][1], "PAUSE")
        self.assertEqual(len(ar.SCN["m2_profile"]["turns"]), 3)
        self.assertEqual(set(ar.TASK_TYPE), set(ar.ORDER))

    def test_cell_sizes_sum_to_the_design(self):
        self.assertEqual(sum(ar.N_CELL.values()), 70)


class TestValidity(unittest.TestCase):
    def test_a0_and_a1_have_no_tools_and_one_session_call(self):
        for arch in ("A0", "A1"):
            self.assertIsNone(ar.v3_problem(arch, {"turns": [turn(arch, 0)]}, 0))
            self.assertIn("tools active", ar.v3_problem(arch, {"turns": [turn(arch, 3, ["x"])]}, 0))
            self.assertIn("session calls", ar.v3_problem(arch, {"turns": [turn(arch, 0, calls=2)]}, 0))
            no_gateway = turn(arch, 0)
            no_gateway["gateway_calls"] = []                                     # a pass without the gateway (the stand-in model directly): the runner's own count decides
            self.assertIsNone(ar.v3_problem(arch, {"turns": [no_gateway]}, 0))
            self.assertIsNone(ar.v3_problem(arch, {"turns": [turn(arch, 0, calls=2, nudged=True)]}, 0))     # the nudge for an empty reply is counted apart
            self.assertIn("carried tools", ar.v3_problem(arch, {"turns": [turn(arch, 0, requests=[{"role": "session", "n_tools": 7}])]}, 0))

    def test_a2_has_exactly_the_five_tools(self):
        ok = turn("A2", 5, ar.A2_TOOLS, calls=3, requests=[{"role": "session", "n_tools": 5}] * 3)
        self.assertIsNone(ar.v3_problem("A2", {"turns": [ok]}, 0))
        wrong = turn("A2", 5, ar.A2_TOOLS[:4] + ["mcp__nanoclaw__send_message"])
        self.assertIn("A2's tools", ar.v3_problem("A2", {"turns": [wrong]}, 0))
        self.assertIn("not 5", ar.v3_problem("A2", {"turns": [turn("A2", 5, ar.A2_TOOLS, requests=[{"role": "session", "n_tools": 32}])]}, 0))

    def test_a3_tool_count_is_checked_once_it_is_known(self):
        self.assertIsNone(ar.v3_problem("A3", {"turns": [turn("A3", 32)]}, 0))
        self.assertIsNone(ar.v3_problem("A3", {"turns": [turn("A3", 32)]}, 32))
        self.assertIn("expected", ar.v3_problem("A3", {"turns": [turn("A3", 5)]}, 32))

    def test_the_runner_must_have_logged_and_have_run_this_architecture_and_persona(self):
        self.assertIn("no arch-log", ar.v3_problem("A1", {"turns": [{"visible": "x", "gateway_calls": [], "gateway_requests": []}]}, 0))
        self.assertIn("ran A3, not A1", ar.v3_problem("A1", {"turns": [turn("A3", 32)]}, 0))
        self.assertIn("persona", ar.v3_problem("A1", {"turns": [turn("A1", 0, persona="deadbeef")]}, 0))


class TestFaults(unittest.TestCase):
    def test_transport_faults(self):
        for status in (402, 429, 500, 503, None):
            self.assertIsNotNone(ar.classify_fail({"status": status, "error": "x"}), status)
        self.assertIsNone(ar.classify_fail({"status": 400, "error": "bad request"}))
        self.assertIsNone(ar.classify_fail({"status": 500, "error": "failed to parse tool call arguments"}))     # the model's own output
        self.assertIn("context", ar.classify_fail({"status": 400, "error": "request exceeds the available context size"}))

    def test_the_runner_apology_is_a_provider_fault(self):
        self.assertTrue(ar.RUNNER_APOLOGY.search("Give me a minute and send it again"))


class TestCostAndTimings(unittest.TestCase):
    def test_run_cost_at_list_price(self):
        prices = {"h": {"input_per_mtok": 0.15, "cached_input_per_mtok": 0.03, "output_per_mtok": 0.5}, "q": {"input_per_mtok": 0.0, "output_per_mtok": 0.0}}
        run = {"turns": [{"gateway_calls": [{"event": "ok", "in": 1_000_000, "cached": 800_000, "out": 100_000}, {"event": "fail", "in": 5, "out": 5}]}]}
        self.assertAlmostEqual(ar.run_cost(run, "h", prices), 0.2 * 0.15 + 0.8 * 0.03 + 0.1 * 0.5, places=9)
        self.assertEqual(ar.run_cost(run, "q", prices), 0.0)
        self.assertEqual(ar.run_cost(run, "mock", prices), 0.0)

    def test_tool_timings_are_matched_by_name_in_order(self):
        events = [{"name": "Read"}, {"name": "mcp__nanoclaw__canvas_query"}, {"name": "mcp__nanoclaw__canvas_query"}]
        timings = [{"name": "mcp__nanoclaw__canvas_query", "startMs": 1, "endMs": 2}, {"name": "read", "startMs": 0, "endMs": 1},
                   {"name": "mcp__nanoclaw__canvas_query", "startMs": 3, "endMs": 4}]
        got = ar.match_timings(events, timings)
        self.assertEqual([g and (g["startMs"], g["endMs"]) for g in got], [(0, 1), (1, 2), (3, 4)])

    def test_done_runs_keeps_the_last_attempt(self):
        path = tempfile.mktemp()
        with open(path, "w") as f:
            f.write(json.dumps({"kind": "env"}) + "\n")
            f.write(json.dumps({"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "attempt": 0, "invalid": "x", "stamp": "s"}) + "\n")
            f.write(json.dumps({"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "attempt": 1, "invalid": None, "stamp": "s"}) + "\n")
        self.assertEqual(ar.done_runs(path), {("h", "A1", "s1_intro", 1): (1, True, "s")})


if __name__ == "__main__":
    unittest.main()
