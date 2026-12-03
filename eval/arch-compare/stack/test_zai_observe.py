"""Tests of zai_observe.py's own logic (no request is sent). Run from eval/arch-compare/stack: python3 -m unittest test_zai_observe."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zai_observe as zo  # noqa: E402


class TestObserve(unittest.TestCase):
    def test_the_default_endpoint_is_the_coding_plans_and_the_key_is_not_in_the_module(self):
        self.assertEqual(zo.CODING, "https://api.z.ai/api/coding/paas/v4")
        self.assertNotEqual(zo.CODING, zo.STANDARD)
        self.assertFalse(hasattr(zo, "KEY"))                                   # read_key() is called by main(), never at import

    def test_fourteen_requests_and_only_the_prefix_ones_are_long(self):
        cs = zo.cases()
        self.assertEqual(len(cs), 14)
        self.assertEqual(sum(1 for _l, b, _s in cs if len(json.dumps(b)) > 5000), 4)
        self.assertEqual(sum(1 for _l, _b, s in cs if s), 2)
        self.assertEqual({b["model"] for _l, b, _s in cs}, {"glm-5.3-flash", "glm-5.4"})
        self.assertTrue(all(b["max_tokens"] == zo.CAP for _l, b, _s in cs))
        disabled = [b for _l, b, _s in cs if (b.get("thinking") or {}).get("type") == "disabled"]
        self.assertEqual(sorted(b["model"] for b in disabled), ["glm-5.3-flash", "glm-5.4"])      # the question the design session asked

    def test_the_long_prefix_is_shown_by_its_hash_not_in_full(self):
        label, body, _s = zo.cases()[8]
        text = zo.shown(body)
        self.assertLess(len(text), 1500)
        self.assertIn(zo.PREFIX_SHA, text)
        self.assertNotIn("Note 150:", text)
        self.assertEqual(zo.shown({"a": 1}), '{"a": 1}')

    def test_an_error_answer_and_an_ordinary_answer_are_summarised(self):
        err = {"response": json.dumps({"error": {"code": "1113", "message": "Insufficient balance or no resource package. Please recharge."}})}
        self.assertEqual(zo.summarize(err), "1113 Insufficient balance or no resource package. Please recharge.")
        ok = {"response": json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": "ok", "reasoning_content": "The user wants ok."}}],
                                      "usage": {"prompt_tokens": 12, "completion_tokens": 30, "completion_tokens_details": {"reasoning_tokens": 25}, "prompt_tokens_details": {"cached_tokens": 8}}})}
        text = zo.summarize(ok)
        for part in ("finish stop", "'ok'", "reasoning_content 18 chars", "reasoning_tokens 25", "in 12", "cached 8", "out 30"):
            self.assertIn(part, text)
        none = {"response": json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}})}
        self.assertIn("reasoning_content 0 chars; reasoning_tokens -", zo.summarize(none))     # a model that did not think shows 0 and "-" (no field)
        self.assertEqual(zo.summarize({"response": "no HTTP answer: timeout"}), "no HTTP answer: timeout")

    def test_a_stream_is_reduced_to_counts_the_last_lines_and_the_usage(self):
        chunks = [{"choices": [{"delta": {"reasoning_content": "hm"}}]}, {"choices": [{"delta": {"reasoning_content": "m"}}]}, {"choices": [{"delta": {"content": "ok"}}]},
                  {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 9, "completion_tokens_details": {"reasoning_tokens": 7}}}]
        raw = "\n\n".join("data: " + json.dumps(c) for c in chunks) + "\n\ndata: [DONE]\n"
        s = json.loads(zo.stream_summary(raw))
        self.assertEqual((s["data_lines"], s["chunks_with_reasoning_content"], s["chunks_with_content"]), (5, 2, 1))
        self.assertEqual(s["usage_in_stream"]["completion_tokens_details"]["reasoning_tokens"], 7)
        self.assertEqual(len(s["last_three_data_lines"]), 3)
        self.assertEqual(s["last_three_data_lines"][-1], "data: [DONE]")
        self.assertIn("2 with reasoning_content", zo.summarize({"response": json.dumps(s)}))

    def test_only_the_headers_that_matter_are_kept(self):
        keep = [h for h in ("Date", "Content-Type", "Retry-After", "X-RateLimit-Remaining", "x-request-id", "Set-Cookie", "Server", "CF-Ray", "X-Forwarded-For") if zo.KEEP_HEADER.match(h)]
        self.assertEqual(keep, ["Date", "Content-Type", "Retry-After", "X-RateLimit-Remaining", "x-request-id"])


if __name__ == "__main__":
    unittest.main()
