"""Tests of the tier-2 entry (arch_tier2.py): each step's plan, the tier stamp, the arguments, and that arch_run is left as it was. No stack is touched.

  cd eval/arch-compare/harness && python3 -B -m unittest test_arch_tier2        (in WSL, after `arch_stack.sh prep`: the runner imports the tag's eval/harness from ~/tai-arch/tai)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import arch_run as ar
    import arch_tier2 as t2
except ImportError as exc:                    # not in WSL, or prep has not run
    raise unittest.SkipTest("arch_run needs the prepared stack (arch_stack.sh prep): %s" % exc)

NAMES = ("cells", "save_line", "A0_ONLY", "SCN", "ORDER", "N_CELL", "TASK_TYPE", "main", "W", "switch", "persona_sha", "v3_problem", "do_turn")


class Base(unittest.TestCase):
    def setUp(self):
        self.orig = {n: getattr(ar, n) for n in NAMES}
        self.orig_results = ar.tai.RESULTS
        self.argv = sys.argv[:]
        self.home = tempfile.mkdtemp(prefix="arch-t2-test-")
        ar.W = self.home                      # apply() makes its results directory under the stack's home: here, a scratch one

    def tearDown(self):
        for n, v in self.orig.items():
            setattr(ar, n, v)
        ar.tai.RESULTS = self.orig_results
        sys.argv[:] = self.argv
        shutil.rmtree(self.home, ignore_errors=True)


class TestPlans(Base):
    def blocks(self, step, plumbing=False):
        saved = t2.apply(step, plumbing)
        try:
            spec = t2.STEPS[step]
            return ar.plan(models=(t2.model_of(step, plumbing),), archs=spec["archs"], only=list(spec["only"]) if spec.get("only") else None)      # (--only is the runner's own argument)
        finally:
            t2.restore(saved)

    def test_a2h_is_70_runs_of_a2_on_h_over_the_eleven_scenarios(self):
        b = self.blocks("a2h")
        self.assertEqual(sum(x[3] for x in b), 70)
        self.assertEqual({(x[0], x[2]) for x in b}, {("h", "A2")})
        self.assertEqual([x[1] for x in b], ar.ORDER)

    def test_a2b_is_70_runs_of_a2_on_b(self):
        b = self.blocks("a2b")
        self.assertEqual(sum(x[3] for x in b), 70)
        self.assertEqual({(x[0], x[2]) for x in b}, {("b", "A2")})
        self.assertEqual([x[1] for x in b], ar.ORDER)

    def test_a0h_is_the_sixty_runs_tier_one_did_not_run(self):
        b = self.blocks("a0h")
        self.assertEqual(sum(x[3] for x in b), 60)
        self.assertEqual({(x[0], x[2]) for x in b}, {("h", "A0")})
        self.assertNotIn("s4_deadline_grade", {x[1] for x in b})
        tier_one = {x[1] for x in ar.plan(models=("h",), archs=("A0",))}
        self.assertEqual(tier_one, {"s4_deadline_grade"})
        self.assertEqual(tier_one | {x[1] for x in b}, set(ar.ORDER))                 # together the eleven scenarios, none twice
        self.assertEqual(sum(x[3] for x in ar.plan(models=("h",), archs=("A0",))) + 60, 70)

    def test_long_session_is_one_run_of_each_architecture(self):
        for step, model in (("long_h", "h"), ("long_b", "b")):
            b = self.blocks(step)
            self.assertEqual(b, [(model, "long_session", a, 1) for a in ("A0", "A1", "A2", "A3")])

    def test_a1r_is_twenty_runs_on_the_two_routed_scenarios(self):
        for step, model in (("a1r_h", "h"), ("a1r_q", "q")):
            b = self.blocks(step)
            self.assertEqual({(x[0], x[2]) for x in b}, {(model, "A1r")})
            self.assertEqual({x[1]: x[3] for x in b}, {"s6_code_review": 10, "s9b_run_code_2turns": 10})

    def test_persona_contrast_is_ten_runs_of_s4_for_each_of_the_two_labels(self):
        b = self.blocks("pc_q")
        self.assertEqual({(x[0], x[2], x[1]): x[3] for x in b}, {("q", "A2F", "s4_deadline_grade"): 10, ("q", "A3S", "s4_deadline_grade"): 10})

    def test_the_variants_are_patched_only_for_their_own_steps(self):
        for step in ("a2h", "long_h", "a0h"):
            before = (ar.switch, ar.persona_sha, ar.v3_problem, ar.do_turn)
            saved = t2.apply(step)
            try:
                self.assertEqual((ar.switch, ar.persona_sha, ar.v3_problem, ar.do_turn), before)
            finally:
                t2.restore(saved)
        saved = t2.apply("a1r_h")
        try:
            self.assertEqual(ar.persona_sha.__module__, "arch_variants")
            self.assertEqual(ar.do_turn.__module__, "arch_variants")
        finally:
            t2.restore(saved)
        saved = t2.apply("pc_q")
        try:
            self.assertEqual(ar.persona_sha.__module__, "arch_variants")
            self.assertNotEqual(ar.do_turn.__module__, "arch_variants")          # the persona contrast has no router
        finally:
            t2.restore(saved)

    def test_nothing_else_is_planned_in_a_step(self):
        saved = t2.apply("a2h")
        try:
            self.assertEqual(ar.plan(models=("b",), archs=("A2",)), [])               # the step names its model: A2 x B is the other step
            self.assertEqual(ar.plan(models=("h",), archs=("A1", "A3")), [])
            self.assertEqual(ar.plan(models=("q",), archs=("A1", "A2", "A3")), [])
        finally:
            t2.restore(saved)

    def test_the_plumbing_pass_plans_the_same_cells_on_the_stand_in_model(self):
        for step in t2.STEPS:
            real, mock = self.blocks(step), self.blocks(step, plumbing=True)
            self.assertEqual({(x[1], x[2], x[3]) for x in real}, {(x[1], x[2], x[3]) for x in mock})        # the same scenario, architecture and number of runs
            self.assertEqual({x[0] for x in mock}, {"mock"})


class TestLongSession(Base):
    def test_the_scenario_is_the_thirty_messages_and_the_pause(self):
        saved = t2.apply("long_h")
        try:
            scn = ar.SCN["long_session"]
            self.assertEqual(scn["kind"], "turns")
            self.assertEqual(scn["persona"], "ann")
            self.assertEqual(scn["turns"], list(ar.scenarios.LONG_TURNS))
            self.assertEqual(scn["turns"].count("PAUSE"), 1)
            self.assertEqual(len([x for x in scn["turns"] if x != "PAUSE"]), 30)
            self.assertEqual(ar.ORDER, ["long_session"])
            self.assertEqual(ar.N_CELL, {"long_session": 1})
            self.assertIsNone(ar.TASK_TYPE["long_session"])
            self.assertEqual(ar.A0_ONLY, {"long_session"})
        finally:
            t2.restore(saved)

    def test_nothing_of_it_is_left_after_restore(self):
        saved = t2.apply("long_b")
        t2.restore(saved)
        self.assertNotIn("long_session", ar.SCN)
        self.assertNotIn("long_session", ar.TASK_TYPE)
        self.assertEqual(ar.ORDER[0], "s1_intro")
        self.assertEqual(len(ar.ORDER), 11)
        self.assertEqual(sum(ar.N_CELL.values()), 70)
        self.assertEqual(ar.A0_ONLY, {"s4_deadline_grade"})

    def test_the_checks_the_analysis_knows_for_it_are_the_list_run_long_used(self):
        import arch_checks as ac
        self.assertEqual(t2.LONG_CHECKS, ac.LONG_IDS)


class TestRestore(Base):
    def test_arch_run_is_as_it_was_after_restore(self):
        before = {n: getattr(ar, n) for n in NAMES}
        results = ar.tai.RESULTS
        for step in t2.STEPS:
            for plumbing in (False, True):
                saved = t2.apply(step, plumbing)
                t2.restore(saved)
                for n in NAMES:
                    self.assertIs(getattr(ar, n), before[n], "%s after %s" % (n, step))
                self.assertEqual(ar.tai.RESULTS, results)
        self.assertEqual(ar.cells(1, ("b",)), [("b", "A1"), ("b", "A3")])
        self.assertEqual(ar.plan(models=("b",), archs=("A0", "A2")), [])                # the tier-1 test of the runner still holds

    def test_importing_changes_nothing(self):
        self.assertEqual(ar.A0_ONLY, {"s4_deadline_grade"})
        self.assertEqual(ar.cells(1, ("h",)), [("h", "A1"), ("h", "A3"), ("h", "A0")])


class TestTierStamp(Base):
    def lines(self, path):
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def test_run_records_get_tier_2_and_the_env_record_is_left_alone(self):
        saved = t2.apply("a2h")
        try:
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "arch-t2.jsonl")
                ar.save_line(path, {"kind": "env", "block": "h|A2|s1_intro|x"})
                ar.save_line(path, {"run_id": "t2-A2-h-s1_intro-01-a0-x", "tier": 1, "arch": "A2", "model_alias": "h", "scenario": "s1_intro"})
                ar.save_line(path, {"note": "not a run"})
                env, run, other = self.lines(path)
        finally:
            t2.restore(saved)
        self.assertNotIn("tier", env)
        self.assertEqual(run["tier"], 2)
        self.assertEqual({k: v for k, v in run.items() if k != "tier"}, {"run_id": "t2-A2-h-s1_intro-01-a0-x", "arch": "A2", "model_alias": "h", "scenario": "s1_intro"})
        self.assertNotIn("tier", other)

    def test_the_runner_without_the_wrapper_still_writes_tier_1(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.jsonl")
            ar.save_line(path, {"run_id": "r", "tier": 1})
            self.assertEqual(self.lines(path)[0]["tier"], 1)

    def test_the_records_are_tagged_main_for_the_analysis_and_written_to_their_own_directory(self):
        tier_one = "%s/arch-main.jsonl" % ar.tai.RESULTS
        saved = t2.apply("a2h")
        try:
            tier_two = "%s/arch-%s.jsonl" % (ar.tai.RESULTS, t2.TAG)
            self.assertEqual(t2.TAG, "main")                                           # arch_analyze reads tier 2 as --tag main --tier 2
            self.assertEqual(tier_two, os.path.join(self.home, "results-t2", "arch-main.jsonl"))
            self.assertNotEqual(tier_two, tier_one)
            self.assertTrue(os.path.isdir(os.path.dirname(tier_two)))
        finally:
            t2.restore(saved)
        self.assertEqual("%s/arch-main.jsonl" % ar.tai.RESULTS, tier_one)

    def test_the_plumbing_pass_has_a_directory_and_a_tag_of_its_own(self):
        saved = t2.apply("long_h", plumbing=True)
        try:
            self.assertEqual(ar.tai.RESULTS, os.path.join(self.home, "results-t2mock"))
            self.assertEqual(t2.PLUMBING_TAG, "plumb")
        finally:
            t2.restore(saved)

    def test_a_real_step_never_shares_a_directory_with_the_plumbing_pass_or_tier_one(self):
        self.assertEqual(len({t2.RESULTS_DIR, t2.PLUMBING_DIR, "results"}), 3)


class TestArguments(Base):
    def test_the_step_fixes_model_arch_and_tag(self):
        self.assertEqual(t2.runner_args("a2b", "run", ["--resume", "--budget-b", "10"]),
                         ["run", "--models", "b", "--archs", "A2", "--tag", "main", "--resume", "--budget-b", "10"])
        self.assertEqual(t2.runner_args("a0h", "plan", []), ["plan", "--models", "h", "--archs", "A0", "--tag", "main"])
        self.assertEqual(t2.runner_args("long_h", "run", ["--a3-tools", "32"]), ["run", "--models", "h", "--archs", "A0,A1,A2,A3", "--tag", "main", "--a3-tools", "32"])
        self.assertEqual(t2.runner_args("a1r_q", "run", ["--resume"]), ["run", "--models", "q", "--archs", "A1r", "--tag", "main", "--only", "s6_code_review,s9b_run_code_2turns", "--resume"])
        self.assertEqual(t2.runner_args("pc_q", "plan", []), ["plan", "--models", "q", "--archs", "A2F,A3S", "--tag", "main", "--only", "s4_deadline_grade"])

    def test_the_plumbing_pass_has_its_own_model_and_tag(self):
        self.assertEqual(t2.runner_args("long_b", "run", [], plumbing=True), ["run", "--models", "mock", "--archs", "A0,A1,A2,A3", "--tag", "plumb"])

    def test_the_caller_cannot_change_them(self):
        for flag in ("--models", "--archs", "--tag", "--pilot"):
            with self.assertRaises(SystemExit):
                t2.runner_args("a2h", "run", [flag, "x"])

    def test_main_hands_the_runner_the_patched_state_and_the_arguments(self):
        seen = {}

        def stub():
            seen["argv"] = sys.argv[1:]
            seen["cells"] = ar.cells(1, ("h", "b", "q"))

        ar.main = stub
        t2.main(["run", "--step", "a2h", "--resume", "--budget-h", "3"])
        self.assertEqual(seen["argv"], ["run", "--models", "h", "--archs", "A2", "--tag", "main", "--resume", "--budget-h", "3"])
        self.assertEqual(seen["cells"], [("h", "A2")])

    def test_main_with_plumbing_runs_the_step_on_mock(self):
        seen = {}
        ar.main = lambda: seen.update(argv=sys.argv[1:], cells=ar.cells(1, ("h", "mock")))
        t2.main(["run", "--step", "long_h", "--plumbing", "--n", "1"])
        self.assertEqual(seen["argv"], ["run", "--models", "mock", "--archs", "A0,A1,A2,A3", "--tag", "plumb", "--n", "1"])
        self.assertEqual(seen["cells"], [("mock", a) for a in ("A0", "A1", "A2", "A3")])

    def test_the_process_label_is_only_for_the_command_line(self):
        self.assertEqual(t2.strip_label(["run", "--step", "a2h", "--process-label", "arch_run.py run (tier 2)", "--resume"]), ["run", "--step", "a2h", "--resume"])
        self.assertEqual(t2.strip_label(["run", "--step", "a2h"]), ["run", "--step", "a2h"])
        seen = {}
        ar.main = lambda: seen.update(argv=sys.argv[1:])
        t2.main(["run", "--step", "a2b", "--process-label", "arch_run.py run (tier 2)", "--budget-b", "10"])
        self.assertEqual(seen["argv"], ["run", "--models", "b", "--archs", "A2", "--tag", "main", "--budget-b", "10"])

    def test_main_refuses_bad_usage(self):
        for argv in ([], ["run"], ["run", "--step"], ["run", "--step", "a3h"], ["go", "--step", "a2h"], ["run", "--stp", "a2h"]):
            with self.assertRaises(SystemExit):
                t2.main(argv)


if __name__ == "__main__":
    unittest.main()
