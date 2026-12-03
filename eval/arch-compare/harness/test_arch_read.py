"""Tests of arch_read.py's selection and printing (stub key outcomes: no checks are run).

  cd eval/arch-compare/harness && python3 -B -m unittest test_arch_read        (in WSL: arch_read imports arch_analyze and arch_checks only in main())
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arch_read as rd  # noqa: E402


def run(model, arch, scenario, k, invalid=None, **extra):
    r = {"model_alias": model, "arch": arch, "scenario": scenario, "k": k, "folder": "f_%s_%s_%s_%d" % (model, arch, scenario, k), "invalid": invalid, "turns": []}
    r.update(extra)
    return r


def ko_fn(failing=(), unscored=()):
    """Key outcomes by stub: the (arch, scenario, k) triples in `failing` fail, those in `unscored` are None, scenarios without a key outcome (long_session) give {}."""
    def fn(r):
        if r.get("scenario") == "long_session":
            return {}
        key = (r.get("arch"), r.get("scenario"), r.get("k"))
        return {"K_" + r["scenario"][:2]: False if key in failing else (None if key in unscored else True)}
    return fn


POOL = [run("h", "A3", "s6_code_review", k) for k in range(1, 11)] + [run("h", "A1", "s6_code_review", k) for k in range(1, 11)] + [run("b", "A3", "s1_intro", k) for k in range(1, 6)]


class TestSelect(unittest.TestCase):
    def test_every_failure_and_two_random_runs_per_cell_and_scenario(self):
        chosen = rd.select(POOL, 1, ko_fn(failing={("A3", "s6_code_review", 3), ("A3", "s6_code_review", 7)}))
        by = {}
        for r, why in chosen:
            by.setdefault((r["model_alias"], r["arch"], r["scenario"]), []).append((r["k"], why))
        self.assertEqual(len(by), 3)                                                     # three cells
        failures = [(k, why) for k, why in by[("h", "A3", "s6_code_review")] if any(w.startswith("failed") for w in why)]
        self.assertEqual({k for k, _w in failures}, {3, 7})                              # both failures are read, whether or not they were also picked
        randoms = [k for k, why in by[("h", "A3", "s6_code_review")] if "random" in why]
        self.assertEqual(len(randoms), 2)
        self.assertEqual(len(by[("h", "A1", "s6_code_review")]), 2)                      # no failure: just the two random runs
        self.assertEqual(len(by[("b", "A3", "s1_intro")]), 2)

    def test_the_choice_is_fixed_by_the_seed_and_does_not_depend_on_the_other_cells(self):
        a = [(r["k"], w) for r, w in rd.select(POOL, 7, ko_fn()) if r["arch"] == "A3" and r["model_alias"] == "h"]
        b = [(r["k"], w) for r, w in rd.select([r for r in POOL if r["arch"] == "A3" and r["model_alias"] == "h"], 7, ko_fn())]
        self.assertEqual(a, b)
        c = [(r["k"], w) for r, w in rd.select(POOL, 8, ko_fn()) if r["arch"] == "A3" and r["model_alias"] == "h"]
        self.assertEqual(rd.select(POOL, 7, ko_fn()), rd.select(POOL, 7, ko_fn()))       # repeatable
        self.assertNotEqual(a, c)                                                        # another seed, another pick (with these ten runs)

    def test_a_run_that_is_both_a_failure_and_a_random_pick_is_printed_once_with_both_reasons(self):
        failing = {("A3", "s1_intro", k) for k in range(1, 6)}
        chosen = rd.select([r for r in POOL if r["scenario"] == "s1_intro"], 1, ko_fn(failing=failing))
        self.assertEqual(len(chosen), 5)                                                 # all five fail, each once
        self.assertEqual(sum(1 for _r, w in chosen if "random" in w), 2)
        self.assertTrue(all(w[0].startswith("failed") for _r, w in chosen))

    def test_invalid_runs_and_the_long_session_are_left_out(self):
        pool = [run("h", "A3", "s6_code_review", 1, invalid="the laptop slept"), run("h", "A3", "s6_code_review", 2), run("h", "A3", "long_session", 1)]
        chosen = rd.select(pool, 1, ko_fn(failing={("A3", "s6_code_review", 1)}))
        self.assertEqual([(r["scenario"], r["k"]) for r, _w in chosen], [("s6_code_review", 2)])

    def test_an_unscored_outcome_is_read_too(self):
        chosen = rd.select([run("h", "A3", "m2_profile", 1)], 1, ko_fn(unscored={("A3", "m2_profile", 1)}))
        self.assertIn("not scored: K_m2", chosen[0][1])

    def test_small_cells_give_what_they_have(self):
        chosen = rd.select([run("q", "A1", "s1_intro", 1)], 1, ko_fn())
        self.assertEqual(len(chosen), 1)


class TestShow(unittest.TestCase):
    def test_a_run_is_printed_with_its_checks_data_and_reply(self):
        r = run("h", "A3", "s6_code_review", 4, turns=[{"user": "can you look at my repo?", "seconds": 61.0, "visible": "your pool never drains the results channel",
                                                        "events": [{"name": "mcp__nanoclaw__github_query", "input": {"action": "file_content", "params": {"path": "pool.go"}}, "result": "package worker\n..."}],
                                                        "writer": {"kind": "recorded"}}])
        rd.KEY_PARTS["s6_code_review"] = [["review_grounded"]]
        out = io.StringIO()
        rd.show(r, ["failed: K_s6"], lambda run_: {"review_grounded": {"ok": False, "why": "pool.go is not in the data"}}, lambda run_: {"K_s6": False}, out)
        text = out.getvalue()
        self.assertIn("h | A3 | s6_code_review | run 4", text)
        self.assertIn("why: failed: K_s6", text)
        self.assertIn("key outcomes: K_s6 False", text)
        self.assertIn("check review_grounded", text)
        self.assertIn("pool.go is not in the data", text)
        self.assertIn("github_query(file_content", text)
        self.assertIn("data from nanoclaw__github_query: package worker", text)
        self.assertIn("reply: your pool never drains the results channel", text)

    def test_a_check_that_cannot_be_computed_is_said(self):
        def boom(run_):
            raise KeyError("x")
        out = io.StringIO()
        rd.show(run("h", "A1", "s1_intro", 1), ["random"], boom, lambda run_: {"K_s1": True}, out)
        self.assertIn("checks: could not be computed (KeyError)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
