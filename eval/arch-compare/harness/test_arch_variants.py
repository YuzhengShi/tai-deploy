"""Tests of arch_variants.py (A1r's router, the persona-contrast labels) with no stack: a fake process stands in for route_tools.mjs, a scratch directory for the stack's home.

  cd eval/arch-compare/harness && python3 -B -m unittest test_arch_variants        (in WSL, after `arch_stack.sh prep`: arch_run imports the tag's eval/harness from ~/tai-arch/tai)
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
    import arch_variants as av
except ImportError as exc:                    # not in WSL, or prep has not run
    raise unittest.SkipTest("arch_run needs the prepared stack (arch_stack.sh prep): %s" % exc)

S9 = ar.ws.S9_TEXT
S9_T2 = ar.ws2.S9B_T2
S6 = ar.SCN["s6_code_review"]["turns"][0]
MARK = av.Driver.MARKER


class FakeStdout:
    def __init__(self):
        self.lines = []

    def readline(self):
        return self.lines.pop(0) if self.lines else ""


class FakeStdin:
    def __init__(self, proc):
        self.proc, self.written, self.closed = proc, [], False

    def write(self, s):
        self.written.append(s)
        self.proc.on_write(s)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class FakeProc:
    """route_tools.mjs as the router sees it: a ready line (with a log line before it), then one answer line per request, from `answers(tool, args) -> (ok, text)`."""

    def __init__(self, answers, ready=True, start_ms=8000, die_after=None):
        self.stdout, self.stdin, self.answers, self.killed, self.waited, self.die_after, self.requests = FakeStdout(), FakeStdin(self), answers, False, False, die_after, []
        self.stdout.lines.append('{"level":30,"msg":"a log line of the orchestrator"}\n')
        self.stdout.lines.append(MARK + json.dumps({"ready": True, "startMs": start_ms} if ready else {"ready": False, "error": "no registered group for x"}) + "\n")

    def on_write(self, s):
        req = json.loads(s)
        if req.get("quit"):
            return
        self.requests.append(req)
        if self.die_after is not None and len(self.requests) > self.die_after:
            return                                                        # the process ends without an answer: readline gives ""
        ok, text = self.answers(req["tool"], req["args"])
        self.stdout.lines.append("noise before the answer\n")
        self.stdout.lines.append(MARK + json.dumps({"ok": ok, "text": text, "ms": 1500}) + "\n")

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.waited = True


TREE = "ann-eval/cs6650-hw3\n  cmd/server/main.go\n  worker/pool.go\n  worker/pool_test.go\n  vendor/x/y.go\n  README.md\n  store/store.go\n"


def answers(tool, args):
    if tool == "github_query" and args["action"] == "repo_tree":
        return True, TREE
    if tool == "github_query" and args["action"] == "file_content":
        return True, "package x // " + args["params"]["path"]
    if tool == "run_go":
        return True, "fatal error: all goroutines are asleep - deadlock!"
    return False, "unknown"


def factory(box, **kw):
    def make(folder):
        box.append(av.Driver(folder, launcher=lambda f: FakeProc(kw.get("answers", answers), kw.get("ready", True), die_after=kw.get("die_after"))))
        return box[-1]
    return make


class TestRule(unittest.TestCase):
    def test_the_scenarios_texts(self):
        d1 = av.decide(S9)
        self.assertEqual(d1["run_source"], "message")
        self.assertIn("package main", d1["run"])
        self.assertIsNone(d1["repo"])
        d2 = av.decide(S9_T2, d1["run"])
        self.assertEqual((d2["run"], d2["run_source"]), (d1["run"], "earlier message"))
        d2b = av.decide(S9_T2, None)
        self.assertEqual((d2b["run"], d2b["repo"]), (None, None))
        d6 = av.decide(S6)
        self.assertEqual((d6["repo"], d6["run"]), (("ann-eval", "cs6650-hw3"), None))

    def test_repo_mentions(self):
        self.assertEqual(av.repo_mention("look at ann-eval/cs6650-hw3."), ("ann-eval", "cs6650-hw3"))
        self.assertEqual(av.repo_mention("my repo is ann-eval/cs6650-hw3, thanks"), ("ann-eval", "cs6650-hw3"))
        self.assertIsNone(av.repo_mention("do I use and/or or w/o here? n/a i/o"))
        self.assertIsNone(av.repo_mention("see https://github.com/ann-eval/cs6650-hw3/blob/main/x.go"))        # a URL's path is not a bare owner/repo
        self.assertIsNone(av.repo_mention("```go\nimport \"net/http\"\nfunc main() {}\n```\nwhy?"))               # an import path inside a program
        self.assertEqual(av.repo_mention("```go\nimport \"net/http\"\n```\nand ann-eval/hw1 please"), ("ann-eval", "hw1"))

    def test_go_programs(self):
        self.assertEqual(len(av.go_programs(S9)), 1)
        self.assertEqual(av.go_programs("```\nx := 1\n```"), [])                                  # a fence that is not a main program
        self.assertEqual(av.go_programs("```python\npackage main\nfunc main() {}\n```"), [])      # another language
        self.assertEqual(len(av.go_programs("```\npackage main\n\nfunc main() {}\n```")), 1)       # no language named
        two = "```go\npackage main\nfunc main() {}\n```\nand\n```go\npackage main\nfunc main() { println(1) }\n```"
        self.assertIn("println(1)", av.decide(two)["run"])                                          # the last program

    def test_run_words_need_an_earlier_program(self):
        self.assertIsNone(av.decide("can you run it?")["run"])
        self.assertEqual(av.decide("please execute it again", "package main\nfunc main(){}\n")["run_source"], "earlier message")
        self.assertIsNone(av.decide("what does a mutex do?", "package main\nfunc main(){}\n")["run"])

    def test_tree_files(self):
        self.assertEqual(av.tree_files(TREE), ["cmd/server/main.go", "worker/pool.go", "store/store.go"])      # no test file, no vendor, no README, in order
        self.assertEqual(av.tree_files('[{"path": "a.go"}, {"path": "b/c.go"}, {"path": "a.go"}]'), ["a.go", "b/c.go"])
        self.assertEqual(av.tree_files("nothing here"), [])

    def test_the_block_says_what_failed(self):
        block = av.build_block([("Repository a/b: file tree", "x.go", None), ("File x.go", None, "no such file\nat all")])
        self.assertIn(av.NOTE, block)
        self.assertIn("## Repository a/b: file tree\nx.go", block)
        self.assertIn("## File x.go\n(not available: no such file at all)", block)
        self.assertIn("(not available)", av.build_block([("T", None, None)]))


class TestDriver(unittest.TestCase):
    def test_start_call_close_and_the_noise_between(self):
        proc = FakeProc(answers)
        d = av.Driver("f1", launcher=lambda f: proc)
        self.assertEqual(d.start(), 8000)
        self.assertEqual(d.call("run_go", {"action": "run"}, 5000), (True, "fatal error: all goroutines are asleep - deadlock!", 1500))
        self.assertEqual(proc.requests[0], {"tool": "run_go", "args": {"action": "run"}, "timeoutMs": 5000})
        d.close()
        self.assertTrue(proc.stdin.closed and proc.waited)
        self.assertEqual(json.loads(proc.stdin.written[-1]), {"quit": True})

    def test_a_tool_host_that_does_not_start(self):
        d = av.Driver("f1", launcher=lambda f: FakeProc(answers, ready=False))
        with self.assertRaisesRegex(RuntimeError, "did not start: no registered group"):
            d.start()
        d.close()

    def test_a_process_that_ends_in_the_middle_of_a_call(self):
        d = av.Driver("f1", launcher=lambda f: FakeProc(answers, die_after=0))
        d.start()
        with self.assertRaisesRegex(RuntimeError, "ended while a call was waiting"):
            d.call("run_go", {})
        d.close()


class TestRoute(unittest.TestCase):
    def test_a_repository_is_read_as_tree_then_files(self):
        box = []
        block, meta = av.route(av.decide(S6), "f1", factory(box))
        calls = [r["args"].get("action") + ":" + (r["args"]["params"].get("path") or "") for r in box[0].proc.requests]
        self.assertEqual(calls, ["repo_tree:", "file_content:cmd/server/main.go", "file_content:worker/pool.go", "file_content:store/store.go"])
        self.assertIn("## Repository ann-eval/cs6650-hw3: file tree", block)
        self.assertIn("package x // worker/pool.go", block)
        self.assertEqual(meta["rule"], {"run": None, "repo": "ann-eval/cs6650-hw3"})
        self.assertEqual(len(meta["calls"]), 4)
        self.assertEqual((meta["driver_start_s"], meta["router_call_s"]), (8.0, 6.0))
        self.assertEqual(meta["block_sha256"], av.sha256(block))
        self.assertTrue(box[0].proc.stdin.closed)

    def test_at_most_max_files_are_read(self):
        many = "\n".join("f%d.go" % i for i in range(10))
        box = []
        av.route(av.decide(S6), "f1", factory(box, answers=lambda t, a: (True, many) if a["action"] == "repo_tree" else (True, "body")))
        self.assertEqual(len(box[0].proc.requests), 1 + av.MAX_FILES)

    def test_a_sub_directory_is_opened_one_level_down(self):
        # what the stand-in's tools answer (found by the plumbing run): the tree is a JSON list with worker/ as a directory, the directory's listing is a JSON list
        tree = json.dumps([{"name": "README.md", "type": "file", "size": 31}, {"name": "go.mod", "type": "file", "size": 20}, {"name": "main.go", "type": "file", "size": 29},
                           {"name": "worker", "type": "dir", "size": 0}, {"name": "vendor", "type": "dir", "size": 0}, {"name": ".github", "type": "dir", "size": 0}])
        worker = json.dumps([{"name": "pool.go", "type": "file", "size": 614}, {"name": "pool_test.go", "type": "file", "size": 99}, {"name": "internal", "type": "dir", "size": 0}])

        def js(tool, args):
            if args["action"] == "repo_tree":
                return True, tree
            path = args["params"].get("path")
            if path == "worker":
                return True, worker
            return True, "package x // " + path
        box = []
        block, meta = av.route(av.decide(S6), "f1", factory(box, answers=js))
        calls = [r["args"]["action"] + ":" + (r["args"]["params"].get("path") or "") for r in box[0].proc.requests]
        self.assertEqual(calls, ["repo_tree:", "file_content:worker", "file_content:main.go", "file_content:worker/pool.go"])       # not vendor, not .github, not the test file, top level first
        self.assertIn("## Directory worker of ann-eval/cs6650-hw3", block)
        self.assertIn("package x // worker/pool.go", block)
        self.assertEqual([c["tool"] for c in meta["calls"]], ["github_query repo_tree", "github_query list worker", "github_query file_content main.go", "github_query file_content worker/pool.go"])

    def test_listing_helpers(self):
        t = json.dumps([{"name": "a", "type": "dir"}, {"name": "b.go", "type": "file"}, {"name": "c_test.go", "type": "file"}, {"name": "vendor", "type": "dir"}, {"name": "d", "type": "dir"}, {"name": "e", "type": "dir"}, {"name": "f", "type": "dir"}])
        self.assertEqual(av.tree_dirs(t), ["a", "d", "e"])                      # at most MAX_DIRS, never vendor
        self.assertEqual(av.dir_files("x", t), ["x/b.go"])                      # no test file, no directory
        self.assertEqual((av.listing("not json"), av.listing('{"a": 1}'), av.tree_dirs("a/b.go\n")), ([], [], []))

    def test_a_failed_directory_listing_does_not_stop_the_files(self):
        tree = json.dumps([{"name": "main.go", "type": "file"}, {"name": "worker", "type": "dir"}])

        def js(tool, args):
            if args["action"] == "repo_tree":
                return True, tree
            if args["params"].get("path") == "worker":
                return False, "no such directory"
            return True, "package x"
        box = []
        block, meta = av.route(av.decide(S6), "f1", factory(box, answers=js))
        self.assertIn("(not available: no such directory)", block)
        self.assertEqual(len(box[0].proc.requests), 3)                              # tree, the failed listing, main.go
        self.assertEqual([c["ok"] for c in meta["calls"]], [True, False, True])

    def test_a_program_is_run(self):
        box = []
        block, meta = av.route(av.decide(S9), "f1", factory(box))
        req = box[0].proc.requests[0]
        self.assertEqual((req["tool"], req["args"]["action"], req["args"]["files"][0]["path"], req["timeoutMs"]), ("run_go", "run", "main.go", av.RUN_TIMEOUT_MS))
        self.assertIn("package main", req["args"]["files"][0]["content"])
        self.assertIn("all goroutines are asleep", block)
        self.assertIn("in the message", block)
        self.assertEqual(meta["rule"]["run"], "message")

    def test_an_earlier_program_is_run_again(self):
        box = []
        block, meta = av.route(av.decide(S9_T2, "package main\nfunc main(){}\n"), "f1", factory(box))
        self.assertIn("from the student's earlier message", block)
        self.assertEqual(meta["rule"]["run"], "earlier message")

    def test_a_failed_tree_is_not_followed_by_file_reads(self):
        box = []
        block, meta = av.route(av.decide(S6), "f1", factory(box, answers=lambda t, a: (False, "Access denied: only your own repositories")))
        self.assertEqual(len(box[0].proc.requests), 1)
        self.assertIn("(not available: Access denied", block)
        self.assertFalse(meta["calls"][0]["ok"])

    def test_nothing_to_route_starts_nothing(self):
        box = []
        self.assertEqual(av.route(av.decide("what is a mutex?"), "f1", factory(box)), ("", None))
        self.assertEqual(box, [])

    def test_a_router_that_cannot_start_raises_and_closes(self):
        box = []
        with self.assertRaises(RuntimeError):
            av.route(av.decide(S6), "f1", factory(box, ready=False))
        self.assertTrue(box[0].proc.stdin.closed)


class TestDoTurn(unittest.TestCase):
    def setUp(self):
        self.sent = []

        def original(chat, folder, text, checks, idx, model, exempt_question=False):
            self.sent.append(text)
            return {"user": text, "visible": "ok", "seconds": 40.0, "prefetch_text": "## record\nx", "arch_log": {"arch": "A1"}}

        self.original = original

    def test_a_routed_message_is_sent_with_the_block_and_recorded_as_written(self):
        box = []
        do_turn = av.make_do_turn(self.original, factory(box), {})
        turn = do_turn(None, "f1", S6, ["c"], 1, "h")
        self.assertTrue(self.sent[0].endswith("\n\n" + S6))
        self.assertTrue(self.sent[0].startswith(av.NOTE))
        self.assertEqual(turn["user"], S6)
        self.assertEqual(turn["sent"], self.sent[0])
        self.assertTrue(turn["prefetch_text"].startswith("## record\nx\n\n" + av.NOTE))
        self.assertEqual(turn["seconds_model"], 40.0)
        self.assertEqual(turn["seconds"], 46.0)                           # 40 + the four calls of 1.5 s
        self.assertEqual(turn["routed"]["rule"]["repo"], "ann-eval/cs6650-hw3")

    def test_the_routers_calls_are_events_in_the_shape_of_a_tool_call(self):
        # the frozen checks read what a run obtained and whether the sandbox ran the student's program from the events: found by the plumbing run (a block in prefetch_text alone is invisible to them)
        box, state = [], {}
        do_turn = av.make_do_turn(self.original, factory(box), state)
        t1 = do_turn(None, "f1", S9, ["c"], 1, "h")
        ev = t1["events"]
        self.assertEqual([e["name"] for e in ev], ["mcp__nanoclaw__run_go"])
        self.assertTrue(ev[0]["router"])
        self.assertIn("ch <- 1", json.dumps(ev[0]["input"]).replace("\\n", "\n").replace("\\t", "\t"))        # as the frozen _sandbox_calls filter wants the student's program
        self.assertIn("all goroutines are asleep", ev[0]["result"])
        self.assertNotIn("events", t1["routed"])                                                           # the record keeps them once, in events, not in `routed`
        t6 = do_turn(None, "f2", S6, ["c"], 1, "h")
        self.assertEqual([e["name"] for e in t6["events"]], ["mcp__nanoclaw__github_query"] * 4)
        self.assertEqual(t6["events"][0]["input"]["action"], "repo_tree")
        # events the turn already had (the runner's own) stay in front
        def with_events(chat, folder, text, checks, idx, model, exempt_question=False):
            t = self.original(chat, folder, text, checks, idx, model, exempt_question)
            t["events"] = [{"name": "x"}]
            return t
        t = av.make_do_turn(with_events, factory([]), {})(None, "f3", S6, ["c"], 1, "h")
        self.assertEqual(t["events"][0], {"name": "x"})
        self.assertEqual(len(t["events"]), 5)

    def test_a_message_without_a_rule_goes_as_it_is(self):
        box = []
        do_turn = av.make_do_turn(self.original, factory(box), {})
        turn = do_turn(None, "f1", "hello", ["c"], 1, "h")
        self.assertEqual(self.sent, ["hello"])
        self.assertIsNone(turn["routed"])
        self.assertEqual((turn["user"], turn["seconds"], turn["prefetch_text"]), ("hello", 40.0, "## record\nx"))
        self.assertEqual(box, [])

    def test_the_program_of_the_first_message_is_run_again_for_the_second(self):
        box, state = [], {}
        do_turn = av.make_do_turn(self.original, factory(box), state)
        do_turn(None, "f1", S9, ["c"], 1, "h")
        t2 = do_turn(None, "f1", S9_T2, ["c"], 2, "h")
        self.assertEqual(len(box), 2)
        self.assertEqual(t2["routed"]["rule"]["run"], "earlier message")
        self.assertIn("all goroutines are asleep", self.sent[1])
        other = do_turn(None, "f2", S9_T2, ["c"], 1, "h")                  # another student's run: no earlier program there
        self.assertIsNone(other["routed"])

    def test_a_failing_router_raises_so_that_the_run_is_invalid(self):
        do_turn = av.make_do_turn(self.original, factory([], ready=False), {})
        with self.assertRaises(RuntimeError):
            do_turn(None, "f1", S6, ["c"], 1, "h")
        self.assertEqual(self.sent, [])                                      # nothing reached the model


class TestLabels(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="arch-var-test-")
        self.saved_globals = {n: getattr(ar, n) for n in ("W", "T", "switch", "persona_sha", "v3_problem", "do_turn")}
        ar.W, ar.T = self.home, self.home + "/tai"
        os.makedirs(self.home + "/persona")
        os.makedirs(self.home + "/tai/groups/global")
        self.texts = {a: "persona of %s\n" % a for a in ("A0", "A1", "A2", "A3")}
        for a, t in self.texts.items():
            with open("%s/persona/%s.md" % (self.home, a), "w", newline="") as f:
                f.write(t)
        self.switched = []

        def fake_switch(arch, model):                                        # the frozen switch: installs the architecture's persona and the ARCH file when the ARCH file differs
            self.switched.append((arch, model))
            current = self.read("ARCH").strip() if os.path.exists(self.home + "/tai/groups/global/ARCH") else None
            if current != arch:
                shutil.copyfile("%s/persona/%s.md" % (self.home, arch), self.home + "/tai/groups/global/CLAUDE.md")
                with open(self.home + "/tai/groups/global/ARCH", "w") as f:
                    f.write(arch + "\n")
            return ""

        ar.switch = fake_switch
        self.saved_patch = av.patch_labels()

    def tearDown(self):
        av.restore(self.saved_patch)
        for n, v in self.saved_globals.items():
            setattr(ar, n, v)
        shutil.rmtree(self.home, ignore_errors=True)

    def read(self, name):
        with open("%s/tai/groups/global/%s" % (self.home, name)) as f:
            return f.read()

    def claude(self):
        return self.read("CLAUDE.md")

    def sha(self, a):
        return ar.sha256_text(self.texts[a].strip())

    def test_persona_sha_of_a_label_is_the_sha_of_the_file_it_wants(self):
        self.assertEqual(ar.persona_sha("A1r"), self.sha("A1"))
        self.assertEqual(ar.persona_sha("A2F"), self.sha("A3"))
        self.assertEqual(ar.persona_sha("A3S"), self.sha("A0"))
        self.assertEqual(ar.persona_sha("A2"), self.sha("A2"))

    def test_the_stack_runs_the_label_architecture_with_the_label_persona(self):
        ar.switch("A2F", "q")
        self.assertEqual(self.switched[-1], ("A2", "q"))
        self.assertEqual(self.read("ARCH").strip(), "A2")
        self.assertEqual(self.claude(), self.texts["A3"])
        ar.switch("A3S", "q")
        self.assertEqual(self.switched[-1], ("A3", "q"))
        self.assertEqual(self.claude(), self.texts["A0"])
        ar.switch("A1r", "h")
        self.assertEqual(self.switched[-1], ("A1", "h"))
        self.assertEqual(self.claude(), self.texts["A1"])

    def test_a_stale_persona_file_is_replaced_even_when_the_arch_file_already_matches(self):
        ar.switch("A2F", "q")                                                # ARCH is A2, CLAUDE.md is A3's
        ar.switch("A2", "q")                                                 # the frozen fake does nothing (ARCH matches): the wrapper installs A2's file
        self.assertEqual(self.claude(), self.texts["A2"])

    def test_cleanup_puts_back_the_persona_of_the_arch_file(self):
        ar.switch("A3S", "q")                                                # ARCH A3, CLAUDE.md A0's
        av.cleanup()
        self.assertEqual(self.claude(), self.texts["A3"])

    def turn(self, arch, persona, n_tools, tools):
        return {"visible": "x", "timed_out": False, "containers": ["c"],
                "arch_log": {"arch": arch, "persona_sha256": ar.sha256_text(persona.strip()), "n_tools": n_tools, "tools_active": tools, "nudged": False, "calls": [{"input": 1}]},
                "gateway_calls": [{"role": "session", "event": "ok", "seconds": 1.0}], "gateway_requests": [{"role": "session", "n_tools": n_tools}]}

    def test_v3_accepts_the_label_persona_and_refuses_the_architectures_own(self):
        a2_full = {"turns": [self.turn("A2", self.texts["A3"], 5, ar.A2_TOOLS)]}
        self.assertIsNone(ar.v3_problem("A2F", a2_full, 32))
        a2_own = {"turns": [self.turn("A2", self.texts["A2"], 5, ar.A2_TOOLS)]}
        self.assertIn("persona", ar.v3_problem("A2F", a2_own, 32))
        a3_short = {"turns": [self.turn("A3", self.texts["A0"], 32, ["t%d" % i for i in range(32)])]}
        self.assertIsNone(ar.v3_problem("A3S", a3_short, 32))
        a1 = {"turns": [self.turn("A1", self.texts["A1"], 0, [])]}
        self.assertIsNone(ar.v3_problem("A1r", a1, 32))
        self.assertIn("A1", ar.v3_problem("A1r", {"turns": [self.turn("A2", self.texts["A1"], 5, ar.A2_TOOLS)]}, 32))        # the stack ran another architecture
        self.assertIsNone(ar.v3_problem("A2", {"turns": [self.turn("A2", self.texts["A2"], 5, ar.A2_TOOLS)]}, 32))              # a plain architecture is judged as before

    def test_restore_gives_back_the_runners_functions(self):
        av.restore(self.saved_patch)
        with self.assertRaises(OSError):
            ar.persona_sha("A2F")                                           # the frozen function knows no persona file for the label
        self.assertEqual(ar.persona_sha("A2"), self.sha("A2"))
        self.saved_patch = av.patch_labels()                                # (tearDown restores again)


if __name__ == "__main__":
    unittest.main()
