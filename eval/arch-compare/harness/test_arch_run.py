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
ar.POWER_CHECK = False        # a Q run's window is read in the Windows event log; these tests do not ask Windows (the test class of the event log switches it on with a stand-in)


def turn(arch, n_tools, tools=(), calls=1, nudged=False, visible="a reply", requests=None, timed_out=False, persona=None):
    sha = persona or ar.persona_sha(arch)
    return {"visible": visible, "timed_out": timed_out, "containers": ["c1"],
            "arch_log": {"arch": arch, "persona_sha256": sha, "n_tools": n_tools, "tools_active": list(tools), "nudged": nudged, "calls": [{"input": 1}] * calls},
            "gateway_calls": [{"role": "session", "event": "ok", "seconds": 1.0}] * calls + [{"role": "writer", "event": "ok", "seconds": 1.0}],
            "gateway_requests": requests if requests is not None else [{"role": "session", "n_tools": n_tools}]}


class TestPlan(unittest.TestCase):
    def test_tier_one_is_500_runs(self):
        """Design 8.1 (revised 2026-12-02): A1 x h, A3 x h, A1 x b, A3 x b (70 each), A0 x h (s4: 10), A1 x q, A2 x q, A3 x q (70 each)."""
        blocks = ar.plan()
        self.assertEqual(sum(b[3] for b in blocks), 500)
        by = {}
        for m, sid, a, n in blocks:
            by[(m, a)] = by.get((m, a), 0) + n
        self.assertEqual(by, {("h", "A1"): 70, ("h", "A3"): 70, ("h", "A0"): 10, ("b", "A1"): 70, ("b", "A3"): 70, ("q", "A1"): 70, ("q", "A2"): 70, ("q", "A3"): 70})

    def test_b_is_planned_like_h_scenario_by_scenario(self):
        b = ar.plan(models=("b",))
        self.assertEqual([x[1] for x in b[:2]], [ar.ORDER[0]] * 2)                          # both architectures of one scenario in a row, then the next scenario
        self.assertEqual(sum(x[3] for x in b), 140)
        self.assertEqual({x[2] for x in b}, {"A1", "A3"})
        firsts = {}
        for m, sid, a, n in b:
            firsts.setdefault(sid, a)
        self.assertEqual(len(set(firsts.values())), 2)                                       # the order alternates from one scenario to the next

    def test_tier_two_cells_of_b_are_not_a_default(self):
        self.assertEqual(ar.cells(1, ("b",)), [("b", "A1"), ("b", "A3")])
        self.assertEqual(ar.plan(models=("b",), archs=("A0", "A2")), [])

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
        self.assertEqual(archs, sorted(archs, key=lambda a: ("A1", "A3", "A2").index(a)))                    # A2 x Q is last (design 8.1)

    def test_pilot_is_every_architecture_on_every_model_six_scenarios_once(self):
        blocks = ar.plan(pilot=True)
        self.assertEqual(len(blocks), 72)
        self.assertTrue(all(n == 1 for *_x, n in blocks))
        self.assertEqual({b[1] for b in blocks}, set(ar.PILOT_SCENARIOS))
        self.assertEqual({(b[0], b[2]) for b in blocks}, {(m, a) for m in ("h", "b", "q") for a in ar.ARCHS})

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


def stops(*calls, visible="a reply", arch="A1", n_tools=0):
    t = turn(arch, n_tools, visible=visible)
    t["gateway_calls"] = [dict(c, event="ok") for c in calls]
    return t


def extra_body(effort="low", clear=False, kind="enabled"):
    return {"thinking": {"type": kind, "clear_thinking": clear}, "reasoning_effort": effort}


def proper(model):
    """The extra_body the gateway should log for a call of this cell (ar.THINKING): thinking disabled for h and b (D15, 2026-12-03), enabled with clear_thinking false and effort max for bmax."""
    w = ar.THINKING[model]
    if w["type"] == "disabled":
        return {"thinking": {"type": "disabled"}}
    return {"thinking": {"type": "enabled", "clear_thinking": w["clear_thinking"]}, "reasoning_effort": w["effort"]}


def hosted(t, model, effort=None, eb="default"):
    """The turn's gateway calls as the gateway logs them for a hosted cell: the alias and the extra_body LiteLLM sent."""
    t["gateway_calls"] = [dict(c) for c in t["gateway_calls"]]
    for c in t["gateway_calls"]:
        c["alias"] = model if c.get("role") == "session" else model + "-writer"
        if eb == "default":
            c["extra_body"] = proper(model) if effort is None else extra_body(effort)
        elif eb is not None:
            c["extra_body"] = eb
    return t


class TestHostedModelRules(unittest.TestCase):
    """Design 9.4 and 8.3, for z.ai's two models (H and B): a refusal (the provider's content filter) and the output cap are results of the model; a request that fails is a fault of the wiring or the provider."""
    scn = {"id": "s1_intro"}

    def setUp(self):
        self._read = ar.tai.read_jsonl

    def tearDown(self):
        ar.tai.read_jsonl = self._read

    def gateway(self, rows):
        ar.tai.read_jsonl = lambda path, since=0: rows

    def test_refusals_and_length_stops_are_recognised_by_the_finish_reason(self):
        self.assertTrue(ar.is_refusal({"event": "ok", "finish_reason": "content_filter"}))
        self.assertFalse(ar.is_refusal({"event": "ok", "finish_reason": "stop"}))
        self.assertFalse(ar.is_refusal({"event": "fail", "finish_reason": "content_filter"}))
        self.assertTrue(ar.is_length_stop({"event": "ok", "finish_reason": "length"}))
        self.assertFalse(ar.is_length_stop({"event": "ok", "finish_reason": "stop"}))
        run = {"turns": [stops({"role": "session", "finish_reason": "content_filter"}, {"role": "writer", "finish_reason": "length"}, {"role": "session", "finish_reason": "stop"})]}
        self.assertEqual(ar.count_stops(run), {"refusals": 1, "refusals_session": 1, "length_stops": 1})
        writer_refused = {"turns": [stops({"role": "writer", "finish_reason": "content_filter"}, {"role": "session", "finish_reason": "stop"})]}
        self.assertEqual(ar.count_stops(writer_refused), {"refusals": 1, "refusals_session": 0, "length_stops": 0})      # the student never sees a refused writer call

    def test_a_failed_request_on_a_hosted_model_is_never_the_models_result(self):
        for model in ("h", "b", "bmax"):
            for status in (500, 502, 529, None):                      # a provider hiccup or a dropped connection: invalid, rerun
                self.gateway([{"ts": 1, "event": "fail", "status": status, "error": "x"}])
                why = ar.validity({"turns": [turn("A1", 0)]}, "A1", model, self.scn, 0, 10, 0.0, 0)
                self.assertIn("gateway fail %s" % status, why)
                self.assertNotIn(ar.HALT, why)
            for status in (400, 401, 402, 403, 404, 429):             # what a repeat cannot change, or a limit: the whole batch stops (halt_reason)
                self.gateway([{"ts": 1, "event": "fail", "status": status, "error": "x"}])
                why = ar.validity({"turns": [turn("A1", 0)]}, "A1", model, self.scn, 0, 10, 0.0, 0)
                self.assertIn(ar.HALT, why, (model, status))
        self.gateway([{"ts": 1, "event": "fail", "status": 400, "error": "bad request"}])
        self.assertIsNone(ar.validity({"turns": [turn("A1", 0)]}, "A1", "q", self.scn, 0, 10, 0.0, 0))      # on the local model a 400 is not a transport fault

    def test_a_refusal_is_a_result_not_a_fault(self):
        self.gateway([])
        refused = hosted(stops({"role": "session", "finish_reason": "content_filter"}, {"role": "session", "finish_reason": "content_filter"}, visible="Something went wrong on my end, send it again"), "b")
        self.assertIsNone(ar.validity({"turns": [refused]}, "A1", "b", self.scn, 0, 10, 0.0, 0))             # the runner's apology after a refusal, and pi's second try: neither makes the run invalid
        unrefused = hosted(stops({"role": "session", "finish_reason": "stop"}, visible="Something went wrong on my end, send it again"), "b")
        self.assertIn("provider-failure", ar.validity({"turns": [unrefused]}, "A1", "b", self.scn, 0, 10, 0.0, 0))

    def test_z_ai_content_filter_in_both_of_its_forms_is_a_result(self):
        self.assertTrue(ar.is_refusal({"event": "ok", "finish_reason": "sensitive"}))                         # the finish reason as z.ai spells it
        blocked = {"event": "fail", "status": 400, "error": "litellm.BadRequestError: ZaiException - System detected potentially unsafe or sensitive content in input or generation."}
        self.assertTrue(ar.is_refusal(blocked))                                                                 # HTTP 400, code 1301
        self.assertTrue(ar.is_refusal({"event": "fail", "status": 400, "error": "code 1301"}))
        self.assertFalse(ar.is_refusal({"event": "fail", "status": 400, "error": "Invalid API parameter, please check the documentation"}))   # 1210 is a fault of the wiring
        self.assertFalse(ar.is_refusal({"event": "fail", "status": 429, "error": "Insufficient balance or no resource package"}))
        # a failed call with code 1301 does not make a run invalid, is counted, and the runner's apology after it is how it looks to the student
        for model in ("h", "b", "bmax"):
            self.gateway([{"ts": 1, "event": "fail", "role": "session", "status": 400, "error": blocked["error"]}])
            t = hosted(stops(visible="Something went wrong on my end, send it again"), model)
            t["gateway_calls"] = [dict(blocked, role="session", alias=model, extra_body=proper(model))] + t["gateway_calls"]
            self.assertIsNone(ar.validity({"turns": [t]}, "A1", model, self.scn, 0, 10, 0.0, 0), model)
            self.assertEqual(ar.count_stops({"turns": [t]})["refusals_session"], 1)

    def test_any_429_or_limit_wording_stops_the_batch_on_the_coding_plan_endpoint(self):
        """2026-12-03: the plan's quota is shared with the live service and what an exhausted quota answers is not known: any 429 (a balance 1113, a limit 1302/1305, an unknown code) halts, nothing is retried."""
        cases = [(429, "litellm.RateLimitError: RateLimitError: ZaiException - Insufficient balance or no resource package. Please recharge."),
                 ("429", "Rate limit reached for requests"),                                   # 1302/1305, as a string status
                 (429, "an answer of a kind nobody has seen"),                                  # a bare 429
                 (403, "Usage limit reached for 5 Hour. Your limit will reset at 2026-12-03 18:00:00"),    # a quota that does not come back as a 429
                 (400, "code 1310: Weekly Limit Exhausted"),
                 (None, "ZaiException - code 1305 overloaded, rate limit")]
        for model in ("h", "b", "bmax"):
            for status, text in cases:
                self.gateway([{"ts": 1, "event": "fail", "status": status, "error": text}])
                why = ar.validity({"turns": [hosted(turn("A1", 0), model)]}, "A1", model, self.scn, 0, 10, 0.0, 0)
                self.assertTrue(why.startswith(ar.HALT) or ar.HALT in why, (model, status, why))
                self.assertNotIn("gateway fail", why)
        self.assertTrue(ar.is_balance_fail({"event": "fail", "error": "429 ... 1113 ..."}))
        self.assertIsNotNone(ar.halt_reason({"event": "fail", "status": 429, "error": "x"}))
        self.assertIsNone(ar.halt_reason({"event": "ok", "status": 429}))                       # only a failed call
        self.assertIsNone(ar.halt_reason({"event": "fail", "status": 500, "error": "internal error"}))
        self.assertIsNone(ar.halt_reason({"event": "fail", "status": None, "error": "connection reset"}))
        # z.ai's content filter is a result, not a halt; but a 429 is tested first, so a 429 that mentions the filter still halts
        self.assertIsNone(ar.halt_reason({"event": "fail", "status": 400, "error": "ZaiException - potentially unsafe or sensitive content in input or generation (1301)"}))
        self.assertIsNotNone(ar.halt_reason({"event": "fail", "status": 429, "error": "sensitive content filter"}))
        # a limit on the LOCAL model is not z.ai's: unchanged (the classification of weak-model experiment)
        self.gateway([{"ts": 1, "event": "fail", "status": 429, "error": "Rate limit"}])
        why = ar.validity({"turns": [turn("A1", 0)]}, "A1", "q", self.scn, 0, 10, 0.0, 0)
        self.assertIn("gateway fail 429", why)
        self.assertNotIn(ar.HALT, why)

    def test_the_halting_reason_is_found_among_other_faults(self):
        self.gateway([{"ts": 1, "event": "fail", "status": 500, "error": "boom"}, {"ts": 2, "event": "fail", "status": 429, "error": "Insufficient balance or no resource package"}])
        why = ar.validity({"turns": [hosted(turn("A1", 0), "h")]}, "A1", "h", self.scn, 0, 10, 0.0, 0)
        self.assertIn(ar.HALT, why)
        self.assertIn("gateway fail 500", why)                                                   # both are kept in the record's reason

    def test_every_call_must_carry_the_cells_thinking_settings(self):
        self.gateway([])
        for model in ("h", "b", "bmax"):
            self.assertIsNone(ar.validity({"turns": [hosted(turn("A1", 0), model)]}, "A1", model, self.scn, 0, 10, 0.0, 0), model)
        # h and b: thinking DISABLED (D15, 2026-12-03): thinking enabled, an effort or a clear_thinking on them is a problem
        for model in ("h", "b"):
            for eb in (extra_body("low"), extra_body("max"), {"thinking": {"type": "disabled"}, "reasoning_effort": "low"}, {"thinking": {"type": "disabled", "clear_thinking": False}}):
                why = ar.validity({"turns": [hosted(turn("A1", 0), model, eb=eb)]}, "A1", model, self.scn, 0, 10, 0.0, 0)
                self.assertIn("thinking disabled", why or "", (model, eb))
        # bmax: enabled, clear_thinking false, effort max
        self.assertIn("reasoning_effort", ar.validity({"turns": [hosted(turn("A1", 0), "bmax", effort="low")]}, "A1", "bmax", self.scn, 0, 10, 0.0, 0))
        self.assertIn("thinking", ar.validity({"turns": [hosted(turn("A1", 0), "bmax", eb={"thinking": {"type": "disabled"}})]}, "A1", "bmax", self.scn, 0, 10, 0.0, 0))
        self.assertIn("clear_thinking", ar.validity({"turns": [hosted(turn("A1", 0), "bmax", eb=extra_body("max", clear=True))]}, "A1", "bmax", self.scn, 0, 10, 0.0, 0))     # preserved thinking must stay on
        self.assertIn("no extra_body", ar.validity({"turns": [hosted(turn("A1", 0), "h", eb=None)]}, "A1", "h", self.scn, 0, 10, 0.0, 0))          # without the proof the setting cannot be checked
        wrong_alias = hosted(turn("A1", 0), "h")
        wrong_alias["gateway_calls"][0]["alias"] = "b"
        self.assertIn("alias", ar.validity({"turns": [wrong_alias]}, "A1", "h", self.scn, 0, 10, 0.0, 0))

    def test_the_main_cells_have_thinking_disabled_and_the_best_version_has_it_at_max(self):
        """D15 (2026-12-03): h and b as the live deployment runs (thinking disabled, so the 2x2 differs in the model only); bmax, GLM-5.4 with thinking at max, is the best version (cell 2b)."""
        self.assertEqual(ar.THINKING["h"], {"type": "disabled"})
        self.assertEqual(ar.THINKING["b"], {"type": "disabled"})
        self.assertEqual(ar.THINKING["bmax"], {"type": "enabled", "clear_thinking": False, "effort": "max"})
        self.assertEqual(ar.EFFORT, {"h": None, "b": None, "bmax": "max"})

    def test_the_thinking_table_is_what_the_gateway_config_says(self):
        """The repository's own config.yaml (read through the same function the environment record uses) must agree with THINKING."""
        home = tempfile.mkdtemp(prefix="arch-cfg-")
        os.makedirs(home + "/gw")
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stack", "gw", "config.yaml")
        with open(src, encoding="utf-8") as f, open(home + "/gw/config.yaml", "w", encoding="utf-8") as g:
            g.write(f.read())
        old = ar.W
        ar.W = home
        try:
            for model, want in ar.THINKING.items():
                self.assertEqual(ar.config_value(model, "type"), want["type"], model)
                self.assertEqual(ar.config_value(model, "reasoning_effort"), want.get("effort"), model)                        # None where thinking is disabled: no effort is sent
                self.assertEqual(ar.config_value(model, "clear_thinking"), None if "clear_thinking" not in want else ("true" if want["clear_thinking"] else "false"), model)
            self.assertIsNone(ar.config_value("q", "reasoning_effort"))
            self.assertIsNone(ar.config_value("q", "type"))
        finally:
            ar.W = old

    def test_every_hosted_alias_is_written_to_the_coding_plan_endpoint_and_not_read_from_keys_env(self):
        """2026-12-03: the endpoint is a literal in the (frozen) config.yaml, so that a stale ZAI_API_BASE line in keys.env cannot send the experiment back to the pay-as-you-go endpoint."""
        home = tempfile.mkdtemp(prefix="arch-cfg-")
        os.makedirs(home + "/gw")
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stack", "gw", "config.yaml")
        with open(src, encoding="utf-8") as f:
            text = f.read()
        with open(home + "/gw/config.yaml", "w", encoding="utf-8") as g:
            g.write(text)
        old = ar.W
        ar.W = home
        try:
            for model in ar.HOSTED:
                self.assertEqual(ar.config_value(model, "api_base"), "https://api.z.ai/api/coding/paas/v4", model)
        finally:
            ar.W = old
        self.assertNotIn("os.environ/ZAI_API_BASE", text)
        self.assertEqual(text.count("api_base: https://api.z.ai/api/coding/paas/v4"), 3)      # the three anchored deployments (each alias's writer shares its anchor)
        self.assertNotIn("api.z.ai/api/paas/v4", text.replace("# ", "").split("model_list:")[1])    # the standard endpoint appears in no deployment

    def test_bmax_is_a_hosted_cell_with_b_prices_and_never_a_main_cell(self):
        self.assertIn("bmax", ar.HOSTED)
        self.assertNotIn("bmax", ar.MODELS)
        prices = {"b": {"input_per_mtok": 1.4, "cached_input_per_mtok": 0.26, "output_per_mtok": 4.4}}
        run = {"turns": [{"gateway_calls": [{"event": "ok", "in": 1000, "cached": 500, "out": 50}]}]}
        self.assertAlmostEqual(ar.run_cost(run, "bmax", prices), (500 * 1.4 + 500 * 0.26 + 50 * 4.4) / 1e6, places=12)
        blocks = ar.plan(models=("b", "bmax"), archs=("A3",), only=["s4_deadline_grade", "s6_code_review", "s9b_run_code_2turns"], pilot=True)     # the pilot's item 15
        self.assertEqual(sorted((m, s) for m, s, a, n in blocks), sorted((m, s) for m in ("b", "bmax") for s in ("s4_deadline_grade", "s6_code_review", "s9b_run_code_2turns")))
        self.assertEqual(sum(b[3] for b in ar.plan()), 500)                                                      # the main plan does not know bmax

    def test_the_run_record_keeps_the_reasoning_text_length_and_the_replay_counts_the_gateway_logs(self):
        """Found by the pilot of 2026-12-03: the gateway logged both, the run record dropped them (the summary's replay column read 0/N)."""
        self.assertIn("reasoning_chars", ar.CALL_FIELDS)
        self.assertIn("replay", ar.REQUEST_FIELDS)
        self.assertIn("reasoning", ar.CALL_FIELDS)
        self.assertIn("extra_body", ar.CALL_FIELDS)                                              # the V3 proof of the effort
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stack", "gw", "arch_callbacks.py"), encoding="utf-8") as f:
            callbacks = f.read()
        for field in ("reasoning_chars", "replay"):
            self.assertIn('"%s"' % field, callbacks, field)                                       # the names are the ones the gateway callback writes
        row = {"event": "ok", "reasoning_chars": 0, "reasoning": 5, "extra_body": {"a": 1}}      # a zero is kept: no reasoning text is a measurement, not a missing field
        self.assertEqual({k: row[k] for k in ar.CALL_FIELDS if row.get(k) is not None}, {"reasoning_chars": 0, "reasoning": 5, "extra_body": {"a": 1}})

    def test_a_laptop_that_slept_invalidates_every_model(self):
        self.gateway([])
        for model in ("h", "b", "q"):
            self.assertIn("slept", ar.validity({"turns": [turn("A1", 0)]}, "A1", model, self.scn, 0, 10, 9.0, 0))

    def test_cost_with_cache_writes_when_a_price_list_has_a_write_price(self):
        prices = {"b": {"input_per_mtok": 4.0, "cached_input_per_mtok": 0.2, "cache_write_per_mtok": 5.0, "output_per_mtok": 20.0}}
        run = {"turns": [{"gateway_calls": [{"event": "ok", "in": 1000, "cached": 500, "cache_write": 200, "out": 50}]}]}
        want = (300 * 4 + 500 * 0.2 + 200 * 5 + 50 * 20) / 1e6
        self.assertAlmostEqual(ar.run_cost(run, "b", prices), want, places=12)
        self.assertEqual(ar.run_cost(run, "h", prices), 0.0)
        no_write_price = {"b": {"input_per_mtok": 4.0, "cached_input_per_mtok": 0.2, "output_per_mtok": 20.0}}
        self.assertAlmostEqual(ar.run_cost(run, "b", no_write_price), (300 * 4 + 500 * 0.2 + 200 * 4 + 50 * 20) / 1e6, places=12)   # a list without a write price charges writes as input

    def test_the_budget_guard_counts_what_the_file_already_holds_of_that_model(self):
        path = tempfile.mktemp()
        with open(path, "w") as f:
            f.write(json.dumps({"kind": "env", "model": "b"}) + "\n")
            f.write(json.dumps({"model_alias": "b", "cost_usd_list": 1.25}) + "\n")
            f.write(json.dumps({"model_alias": "b", "cost_usd_list": 0.75, "invalid": "x"}) + "\n")      # invalid attempts cost money too
            f.write(json.dumps({"model_alias": "h", "cost_usd_list": 9.0}) + "\n")
        self.assertAlmostEqual(ar.spent_in(path, "b"), 2.0)
        self.assertEqual(ar.spent_in(path + ".none", "b"), 0.0)


class TestPowerEvents(unittest.TestCase):
    """Design 8.3: a Q run during which the laptop slept, the lid closed or the power source changed does not count; every block is checked against the Windows event log."""
    scn = {"id": "s1_intro"}

    def setUp(self):
        self._read, self._ps, self._check, self._events = ar.tai.read_jsonl, ar.win_ps, ar.POWER_CHECK, ar.power_events
        ar.tai.read_jsonl = lambda path, since=0: []

    def tearDown(self):
        ar.tai.read_jsonl, ar.win_ps, ar.POWER_CHECK, ar.power_events = self._read, self._ps, self._check, self._events

    def test_the_query_json_is_parsed_whether_it_holds_one_event_or_many(self):
        one = '{"t":"2026-12-03T05:00:00.0000000Z","p":"Microsoft-Windows-Kernel-Power","id":42}'
        many = "[%s,%s]" % (one, '{"t":"2026-12-03T05:01:00.0000000Z","p":"Microsoft-Windows-Kernel-Power","id":172}')
        self.assertEqual(ar.parse_power_events(one), [{"t": "2026-12-03T05:00:00.0000000Z", "p": "Microsoft-Windows-Kernel-Power", "id": 42}])
        self.assertEqual(len(ar.parse_power_events(many)), 2)
        self.assertEqual(ar.parse_power_events("[]"), [])
        self.assertIsNone(ar.parse_power_events("not json at all"))
        self.assertIsNone(ar.parse_power_events(""))

    def test_sleep_resume_power_source_clock_and_restart_events_are_flagged_and_the_rest_ignored(self):
        events = [{"t": "T1", "p": "Microsoft-Windows-Kernel-Power", "id": 42}, {"t": "T2", "p": "Microsoft-Windows-Kernel-Power", "id": 107},
                  {"t": "T3", "p": "Microsoft-Windows-Kernel-Power", "id": 105}, {"t": "T4", "p": "Microsoft-Windows-Kernel-Power", "id": 172},      # 172: connectivity in standby, noise
                  {"t": "T5", "p": "Microsoft-Windows-Kernel-General", "id": 1}, {"t": "T6", "p": "EventLog", "id": 6008}, {"t": "T7", "p": "EventLog", "id": 6013}]
        flagged = ar.flag_power_events(events)
        self.assertEqual(len(flagged), 4)                                                                    # the clock event (Kernel-General 1) is left to the drift check: Windows logs it for every small correction
        self.assertTrue(any("entering sleep" in f for f in flagged) and any("resumed from sleep" in f for f in flagged) and any("power source" in f for f in flagged))
        self.assertTrue(any("unexpected" in f for f in flagged))
        self.assertFalse(any("time was changed" in f for f in flagged))
        self.assertEqual(ar.flag_power_events([]), [])
        self.assertEqual(ar.flag_power_events(None), [])

    def test_power_events_reads_the_log_and_the_battery_through_windows(self):
        answers = {"Get-WinEvent": '[{"t":"2026-12-03T05:00:00.0000000Z","p":"Microsoft-Windows-Kernel-Power","id":42}]', "Win32_Battery": '{"BatteryStatus":1}'}
        ar.win_ps = lambda script, timeout=30: next(v for k, v in answers.items() if k in script)
        flagged, checked = ar.power_events(1796260000, 1796260600)
        self.assertTrue(checked)
        self.assertEqual(len(flagged), 2)
        self.assertTrue(any("entering sleep" in f for f in flagged) and any("on battery" in f for f in flagged))
        answers.update({"Get-WinEvent": "[]", "Win32_Battery": '{"BatteryStatus":2}'})                    # nothing in the window and on AC
        self.assertEqual(ar.power_events(1796260000, 1796260600), ([], True))
        ar.win_ps = lambda script, timeout=30: ""                                                           # Windows cannot be asked: nothing flagged, and the record says it was not checked
        self.assertEqual(ar.power_events(1796260000, 1796260600), ([], False))

    def test_a_q_run_with_a_power_event_is_invalid_and_the_record_says_what_was_checked(self):
        ar.POWER_CHECK = True
        ar.power_events = lambda a, b: (["2026-12-03T05:00:00Z Kernel-Power 42: the system is entering sleep"], True)
        run = {"turns": [turn("A1", 0)]}
        why = ar.validity(run, "A1", "q", self.scn, 0, 10, 0.0, 0)
        self.assertIn("power changed during the run", why)
        self.assertEqual(run["power_events"]["checked"], True)
        self.assertEqual(len(run["power_events"]["flagged"]), 1)
        ar.power_events = lambda a, b: ([], True)
        run = {"turns": [turn("A1", 0)]}
        self.assertIsNone(ar.validity(run, "A1", "q", self.scn, 0, 10, 0.0, 0))
        self.assertEqual(run["power_events"], {"checked": True, "flagged": []})
        ar.power_events = lambda a, b: (_ for _ in ()).throw(AssertionError("a hosted model is not checked against the laptop's event log"))
        self.assertIsNone(ar.validity({"turns": [hosted(turn("A1", 0), "h")]}, "A1", "h", self.scn, 0, 10, 0.0, 0))


class TestBattery(unittest.TestCase):
    """Design session, 2026-12-03: the hosted runs may use the battery, but below 20% the batch pauses between runs until the charger is connected; a Q run always needs the charger."""

    def setUp(self):
        self._info, self._sleep, self._status = ar.battery_info, ar.time.sleep, ar.STATUS_FILE
        ar.STATUS_FILE = os.path.join(tempfile.mkdtemp(prefix="arch-bat-"), "status.txt")

    def tearDown(self):
        ar.battery_info, ar.time.sleep, ar.STATUS_FILE = self._info, self._sleep, self._status

    def test_who_has_to_wait(self):
        for model in ("h", "b", "bmax"):
            self.assertFalse(ar.battery_must_wait(model, 2, 15), model)           # on AC: never, at any charge
            self.assertFalse(ar.battery_must_wait(model, 1, 21), model)           # on battery above the limit: goes on
            self.assertTrue(ar.battery_must_wait(model, 1, 19), model)            # on battery below it: waits
            self.assertTrue(ar.battery_must_wait(model, 5, 4), model)             # critical: waits
            self.assertFalse(ar.battery_must_wait(model, None, None), model)      # no reading, no battery: nothing to wait for
        self.assertTrue(ar.battery_must_wait("q", 1, 95))                          # the local model needs the charger whatever the charge
        self.assertFalse(ar.battery_must_wait("q", 2, 50))
        self.assertFalse(ar.battery_must_wait("q", 3, 100))                        # fully charged on AC

    def test_the_wait_ends_when_the_charger_is_connected_and_leaves_a_status_file_meanwhile(self):
        readings = iter([(1, 18), (1, 17), (2, 17)])
        ar.battery_info = lambda: next(readings)
        slept, seen = [], []
        ar.time.sleep = lambda s: (slept.append(s), seen.append(os.path.exists(ar.STATUS_FILE)))
        waited = ar.battery_wait("h", poll=60)
        self.assertEqual(slept, [60, 60])                                          # two readings on battery, then the third on AC
        self.assertEqual(seen, [True, True])                                       # the status file existed while it waited
        self.assertFalse(os.path.exists(ar.STATUS_FILE))                           # and is gone when it goes on
        self.assertGreaterEqual(waited, 0)

    def test_no_wait_at_all_when_nothing_is_wrong(self):
        ar.battery_info = lambda: (2, 60)
        ar.time.sleep = lambda s: self.fail("it slept although the laptop is on AC")
        ar.battery_wait("h")
        ar.battery_wait("q")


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

    def test_a_halted_attempt_is_not_a_try(self):
        """The batch stops on a limit and is resumed later: three halts must not use up the three tries, or the run would never be made (the loop starts at last attempt + 1)."""
        path = tempfile.mktemp()
        row = {"model_alias": "h", "arch": "A1", "scenario": "s1_intro", "k": 1, "stamp": "s"}
        with open(path, "w") as f:
            for a in (0, 0, 0):                                                             # three halts, each saved as attempt 0 (the run is redone under the same number)
                f.write(json.dumps(dict(row, attempt=a, invalid="HALT: z.ai answered 429", halted=True)) + "\n")
        self.assertEqual(ar.done_runs(path), {})                                             # nothing counts: the main loop starts the run at attempt 0
        with open(path, "a") as f:                                                           # a real invalid attempt 0 (a 5xx), then a halt at attempt 1, then another
            f.write(json.dumps(dict(row, attempt=0, invalid="gateway fail 500: x")) + "\n")
            f.write(json.dumps(dict(row, attempt=1, invalid="HALT: z.ai answered 429", halted=True)) + "\n")
        self.assertEqual(ar.done_runs(path), {("h", "A1", "s1_intro", 1): (0, False, "s")})  # the loop starts again at attempt 1
        with open(path, "a") as f:
            f.write(json.dumps(dict(row, attempt=1, invalid=None, halted=False)) + "\n")
        self.assertEqual(ar.done_runs(path), {("h", "A1", "s1_intro", 1): (1, True, "s")})


if __name__ == "__main__":
    unittest.main()
