"""Tests of zai_distinguish.py's own logic (no request is sent). Run from eval/arch-compare/stack: python3 -m unittest test_zai_distinguish."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zai_distinguish as zd  # noqa: E402


def row(status, text=None):
    resp = json.dumps({"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 20, "completion_tokens": 9}}) if status == 200 else json.dumps({"error": {"code": "1113", "message": "x"}})
    return {"status": status, "response": resp}


class TestDistinguish(unittest.TestCase):
    def test_every_request_is_thinking_disabled_temperature_zero_and_the_prompts_are_long_answers(self):
        for model in zd.MODELS:
            for _n, prompt in zd.PROMPTS:
                for greedy in (True, False):
                    b = zd.body(model, prompt, greedy)
                    self.assertEqual(b["thinking"], {"type": "disabled"})
                    self.assertEqual(b["temperature"], 0)
                    if greedy:
                        self.assertIs(b["do_sample"], False)
                    else:
                        self.assertNotIn("do_sample", b)
                    self.assertGreaterEqual(b["max_tokens"], 600)
        self.assertEqual(len(zd.PROMPTS), 3)
        self.assertEqual(zd.MODELS, ("glm-5.3-flash", "glm-5.4"))

    def test_the_verdict_has_four_outcomes(self):
        self.assertEqual(zd.verdict([("a", "b"), ("c", "d"), ("e", "f")])[0], 0)
        self.assertEqual(zd.verdict([("same", "same"), ("c", "d"), ("e", "f")])[0], 2)
        self.assertEqual(zd.verdict([("s1", "s1"), ("s2", "s2"), ("s3", "s3")])[0], 1)
        self.assertEqual(zd.verdict([("s1", "s1"), (None, "x"), ("s3", "s3")])[0], 3)
        self.assertEqual(zd.verdict([])[0], 3)
        self.assertIn("stop before the B block", zd.verdict([("s", "s")])[1])

    def test_answers_are_read_from_a_200_row_only_and_compared_after_strip(self):
        self.assertEqual(zd.content_of(row(200, "  text\n")), "text")
        self.assertIsNone(zd.content_of(row(429)))
        self.assertIsNone(zd.content_of({"status": 200, "response": "not json"}))
        self.assertEqual(zd.common_prefix("abcdef", "abcxyz"), 3)
        self.assertEqual(zd.common_prefix("", "abc"), 0)
        self.assertEqual(zd.usage_of(row(200, "x"))[:2], (20, 9))

    def test_the_stop_statuses_are_the_refusals_of_the_observation_script(self):
        self.assertEqual(zd.STOP_STATUSES, zd.zo.REFUSED)


if __name__ == "__main__":
    unittest.main()
