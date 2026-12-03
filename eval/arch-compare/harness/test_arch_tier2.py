"""Tests of the tier-2 entry (arch_tier2.py): each step's plan, the tier stamp, the arguments, and that arch_run is left as it was. No stack is touched.

  cd eval/arch-compare/harness && python3 -B -m unittest test_arch_tier2        (in WSL, after `arch_stack.sh prep`: the runner imports the tag's eval/harness from ~/tai-arch/tai)
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import arch_run as ar
    import arch_tier2 as t2
except ImportError as exc:                    # not in WSL, or prep has not run
    raise unittest.SkipTest("arch_run needs the prepared stack (arch_stack.sh prep): %s" % exc)


class Base(unittest.TestCase):
    def setUp(self):
        self.orig = (ar.cells, ar.save_line, ar.A0_ONLY, ar.main, sys.argv[:])

    def tearDown(self):
        ar.cells, ar.save_line, ar.A0_ONLY, ar.main = self.orig[:4]
        sys.argv[:] = self.orig[4]


class TestPlans(Base):
    def blocks(self, step):
        saved = t2.apply(step)
        try:
            spec = t2.STEPS[step]
            return ar.plan(models=(spec["model"],), archs=(spec["arch"],))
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

    def test_nothing_else_is_planned_in_a_step(self):
        saved = t2.apply("a2h")
        try:
            self.assertEqual(ar.plan(models=("b",), archs=("A2",)), [])               # the step names its model: A2 x B is the other step
            self.assertEqual(ar.plan(models=("h",), archs=("A1", "A3")), [])
            self.assertEqual(ar.plan(models=("q",), archs=("A1", "A2", "A3")), [])
        finally:
            t2.restore(saved)


class TestRestore(Base):
    def test_arch_run_is_as_it_was_after_restore(self):
        before = (ar.cells, ar.save_line, set(ar.A0_ONLY))
        saved = t2.apply("a0h")
        self.assertIsNot(ar.cells, before[0])
        self.assertIsNot(ar.save_line, before[1])
        self.assertNotIn("s1_intro", before[2])
        t2.restore(saved)
        self.assertIs(ar.cells, before[0])
        self.assertIs(ar.save_line, before[1])
        self.assertEqual(set(ar.A0_ONLY), before[2])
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

    def test_results_go_to_their_own_file(self):
        self.assertEqual(t2.TAG, "t2")
        self.assertNotEqual("%s/arch-%s.jsonl" % (ar.tai.RESULTS, t2.TAG), "%s/arch-main.jsonl" % ar.tai.RESULTS)


class TestArguments(Base):
    def test_the_step_fixes_model_arch_and_tag(self):
        self.assertEqual(t2.runner_args("a2b", "run", ["--resume", "--budget-b", "10"]),
                         ["run", "--models", "b", "--archs", "A2", "--tag", "t2", "--resume", "--budget-b", "10"])
        self.assertEqual(t2.runner_args("a0h", "plan", []), ["plan", "--models", "h", "--archs", "A0", "--tag", "t2"])

    def test_the_caller_cannot_change_them(self):
        for flag in ("--models", "--archs", "--tag", "--pilot"):
            with self.assertRaises(SystemExit):
                t2.runner_args("a2h", "run", [flag, "x"])

    def test_main_hands_the_runner_the_patched_state_and_the_arguments(self):
        seen = {}

        def stub():
            seen["argv"] = sys.argv[1:]
            seen["cells"] = ar.cells(1, ("h", "b", "q"))
            seen["tier_of_a_record"] = None

        ar.main = stub
        t2.main(["run", "--step", "a2h", "--resume", "--budget-h", "3"])
        self.assertEqual(seen["argv"], ["run", "--models", "h", "--archs", "A2", "--tag", "t2", "--resume", "--budget-h", "3"])
        self.assertEqual(seen["cells"], [("h", "A2")])

    def test_the_process_label_is_only_for_the_command_line(self):
        self.assertEqual(t2.strip_label(["run", "--step", "a2h", "--process-label", "arch_run.py run (tier 2)", "--resume"]), ["run", "--step", "a2h", "--resume"])
        self.assertEqual(t2.strip_label(["run", "--step", "a2h"]), ["run", "--step", "a2h"])
        seen = {}
        ar.main = lambda: seen.update(argv=sys.argv[1:])
        t2.main(["run", "--step", "a2b", "--process-label", "arch_run.py run (tier 2)", "--budget-b", "10"])
        self.assertEqual(seen["argv"], ["run", "--models", "b", "--archs", "A2", "--tag", "t2", "--budget-b", "10"])

    def test_main_refuses_bad_usage(self):
        for argv in ([], ["run"], ["run", "--step"], ["run", "--step", "a3h"], ["go", "--step", "a2h"], ["run", "--stp", "a2h"]):
            with self.assertRaises(SystemExit):
                t2.main(argv)


if __name__ == "__main__":
    unittest.main()
