"""Tests of the Anthropic stand-in (stack/anthropic_stub.py): that it rejects what Claude Opus 5.5 rejects, binds thinking blocks to their conversation, counts cache tokens the
way Anthropic's usage does (input_tokens WITHOUT the cache parts), and speaks the streaming protocol. Run: python3 -m unittest stack/test_anthropic_stub.py (from eval/arch-compare)."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_tmp = tempfile.mkdtemp()
os.environ["STUB_LOG"] = os.path.join(_tmp, "log.jsonl")
os.environ["STUB_BODIES"] = os.path.join(_tmp, "bodies.jsonl")
os.environ["MOCK_LOG"] = os.path.join(_tmp, "mock.jsonl")
import anthropic_stub as st  # noqa: E402

HDR = {"x-api-key": "k"}
TOOL = {"name": "mcp__nanoclaw__canvas_query", "description": "d", "input_schema": {"type": "object", "properties": {}}}


def req(text="hi", **kw):
    body = {"model": st.MODEL, "max_tokens": 4096, "system": "You are TAi.", "messages": [{"role": "user", "content": "<message>%s</message>" % text}]}
    body.update(kw)
    return body


class Check(unittest.TestCase):
    def err(self, body, headers=HDR):
        return st.check(body, headers)[1]

    def test_plain_request_passes(self):
        self.assertIsNone(self.err(req()))

    def test_rejections_of_opus_5_5(self):
        self.assertEqual(self.err(req(thinking={"type": "disabled"}))[0], 400)
        self.assertEqual(self.err(req(thinking={"type": "enabled", "budget_tokens": 2000}))[0], 400)
        self.assertIsNone(self.err(req(thinking={"type": "adaptive"})))
        for k in ("temperature", "top_p", "top_k"):
            self.assertEqual(self.err(req(**{k: 0.1}))[0], 400)
        self.assertEqual(self.err(req(tools=[TOOL], tool_choice={"type": "any"}))[0], 400)
        self.assertEqual(self.err(req(tools=[TOOL], tool_choice={"type": "tool", "name": TOOL["name"]}))[0], 400)
        self.assertIsNone(self.err(req(tools=[TOOL], tool_choice={"type": "auto"})))
        self.assertEqual(self.err(req(model="claude-opus-5"))[0], 404)
        self.assertEqual(self.err(req(), headers={})[0], 401)

    def test_prefill_and_empty_text_and_orphan_tool_use(self):
        b = req()
        b["messages"].append({"role": "assistant", "content": "ok"})
        self.assertEqual(self.err(b)[0], 400)
        b = req()
        b["messages"] = [{"role": "user", "content": [{"type": "text", "text": "  "}]}]
        self.assertIn("non-empty", self.err(b)[2])
        b = req()
        b["messages"] += [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "x", "input": {}}]}, {"role": "user", "content": "again"}]
        self.assertIn("tool_result", self.err(b)[2])

    def test_flags(self):
        flags, err = st.check(req(fallbacks=[{"model": "x"}], weird=1), HDR)
        self.assertIsNone(err)
        self.assertIn("fallbacks", flags)
        self.assertIn("top-level key weird", flags)


class Binding(unittest.TestCase):
    def conversation(self):
        first = req("due this week", tools=[TOOL])
        blocks, stop, _ = st.answer(first)
        self.assertEqual(stop, "tool_use")
        use = [b for b in blocks if b["type"] == "tool_use"][0]
        second = req("due this week", tools=[TOOL])
        second["messages"] += [{"role": "assistant", "content": blocks}, {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use["id"], "content": "[]"}]}]
        return first, blocks, second

    def test_replayed_block_is_accepted(self):
        _, _, second = self.conversation()
        self.assertIsNone(st.check(second, HDR)[1])

    def test_markers_do_not_matter_but_an_edit_does(self):
        _, _, second = self.conversation()
        second["system"] = [{"type": "text", "text": "You are TAi.", "cache_control": {"type": "ephemeral"}}]
        self.assertIsNone(st.check(second, HDR)[1])                       # a moved marker and a list-shaped system prompt are the same conversation
        second["messages"][0]["content"] = "<message>something else</message>"
        err = st.check(second, HDR)[1]
        self.assertEqual(err[0], 400)
        self.assertIn("bound to a different conversation", err[2])

    def test_stripped_blocks_are_fine(self):
        _, blocks, second = self.conversation()
        second["messages"][1]["content"] = [b for b in blocks if b["type"] != "thinking"]
        self.assertIsNone(st.check(second, HDR)[1])


class Answer(unittest.TestCase):
    def test_refusal_and_max_tokens(self):
        blocks, stop, details = st.answer(req("[[refuse]]"))
        self.assertEqual((blocks, stop, details["category"]), ([], "refusal", "cyber"))
        self.assertEqual(st.answer(req("[[long]]"))[1], "max_tokens")

    def test_text_answer_starts_with_an_empty_thinking_block(self):
        blocks, stop, _ = st.answer(req("hi"))
        self.assertEqual(stop, "end_turn")
        self.assertEqual(blocks[0]["type"], "thinking")
        self.assertEqual(blocks[0]["thinking"], "")
        self.assertTrue(blocks[0]["signature"])
        self.assertEqual(blocks[1]["type"], "text")


class Cache(unittest.TestCase):
    def big(self, tail):
        return {"model": st.MODEL, "max_tokens": 1000, "system": [{"type": "text", "text": "persona " * 800, "cache_control": {"type": "ephemeral"}}],
                "tools": [dict(TOOL, cache_control={"type": "ephemeral"})],
                "messages": [{"role": "user", "content": [{"type": "text", "text": tail, "cache_control": {"type": "ephemeral"}}]}]}

    def test_write_then_read_and_input_excludes_the_cache_parts(self):
        store = {}
        a = st.simulate_cache(self.big("first question"), store)
        total = sum(st.tokens_of(t) for t, _ in st.segments(self.big("first question")))
        self.assertEqual(a[2], 0)                        # no read the first time
        self.assertGreater(a[1], 1000)                   # a write of the whole prefix up to the last marker
        self.assertEqual(a[0] + a[1] + a[2], total)
        b = st.simulate_cache(self.big("second question"), store)
        self.assertGreater(b[2], 1000)                   # the persona and tools are a read now
        self.assertLess(b[0], 50)                        # only the new question is input
        self.assertEqual(b[0] + b[1] + b[2], sum(st.tokens_of(t) for t, _ in st.segments(self.big("second question"))))

    def test_no_markers_no_cache(self):
        body = {"model": st.MODEL, "max_tokens": 10, "system": "persona " * 800, "messages": [{"role": "user", "content": "q"}]}
        inp, creation, read, markers = st.simulate_cache(body, {})
        self.assertEqual((creation, read, markers), (0, 0, 0))
        self.assertGreater(inp, 1000)

    def test_short_prefix_is_not_cached(self):
        body = {"model": st.MODEL, "max_tokens": 10, "system": [{"type": "text", "text": "short", "cache_control": {"type": "ephemeral"}}], "messages": [{"role": "user", "content": "q"}]}
        self.assertEqual(st.simulate_cache(body, {})[1:3], (0, 0))


class Wire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), st.Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def post(self, body, path="/v1/messages?beta=true"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST", path, json.dumps(body), {"content-type": "application/json", "x-api-key": "k"})
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_non_streaming(self):
        status, raw = self.post(req("hi"))
        msg = json.loads(raw)
        self.assertEqual((status, msg["type"], msg["stop_reason"]), (200, "message", "end_turn"))
        self.assertIn("input_tokens", msg["usage"])

    def test_streaming_events_in_order(self):
        status, raw = self.post(req("due this week", tools=[TOOL], stream=True))
        self.assertEqual(status, 200)
        names = [line[7:] for line in raw.splitlines() if line.startswith("event: ")]
        self.assertEqual(names[0], "message_start")
        self.assertEqual(names[-2:], ["message_delta", "message_stop"])
        self.assertEqual(names.count("content_block_start"), names.count("content_block_stop"))
        data = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: ")]
        tool = [d for d in data if d.get("type") == "content_block_start" and d["content_block"]["type"] == "tool_use"]
        self.assertEqual(len(tool), 1)
        partial = "".join(d["delta"]["partial_json"] for d in data if d.get("delta", {}).get("type") == "input_json_delta")
        self.assertEqual(json.loads(partial), {"action": "my_grades"})
        self.assertEqual([d for d in data if d.get("type") == "message_delta"][0]["delta"]["stop_reason"], "tool_use")

    def test_streaming_refusal(self):
        _, raw = self.post(req("[[refuse]]", stream=True))
        data = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: ")]
        delta = [d for d in data if d.get("type") == "message_delta"][0]["delta"]
        self.assertEqual((delta["stop_reason"], delta["stop_details"]["type"]), ("refusal", "refusal"))

    def test_error_shape(self):
        status, raw = self.post(req(thinking={"type": "disabled"}))
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw)["error"]["type"], "invalid_request_error")


if __name__ == "__main__":
    unittest.main()
