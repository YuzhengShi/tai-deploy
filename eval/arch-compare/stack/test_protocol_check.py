"""Tests of protocol_check.py (design 8.5 item 16). Run from eval/arch-compare/stack: python3 -m unittest test_protocol_check."""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_check as pc  # noqa: E402

SCHEMA = {"type": "object", "properties": {"action": {"type": "string", "enum": ["a", "b"]}, "n": {"type": "integer"}}, "required": ["action"]}
TOOLS = [("alpha", "does alpha", SCHEMA), ("beta", "does beta", {"type": "object", "properties": {}})]


def chat(system="You are TAi.", tools=TOOLS, user="it is 10:45 on day 3"):
    body = {"model": "h", "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": n, "description": d, "parameters": s}} for n, d, s in tools]
    return body


def anthropic(system="You are TAi.", tools=TOOLS, user="it is 10:46 on day 3"):
    body = {"model": "b", "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], "messages": [{"role": "user", "content": [{"type": "text", "text": user}]}]}
    if tools:
        body["tools"] = [{"name": n, "description": d, "input_schema": s, "eager_input_streaming": True} for n, d, s in tools]
        body["tools"][-1]["cache_control"] = {"type": "ephemeral"}
    return body


class TestCompare(unittest.TestCase):
    def test_the_same_text_in_the_two_formats_is_the_same(self):
        diffs, notes = pc.compare(chat(), anthropic())
        self.assertEqual(diffs, [])
        self.assertTrue(any("same order: yes" in n for n in notes))
        self.assertTrue(any("blanked: yes" in n for n in notes))                          # 10:45 against 10:46 is a clock, not a difference

    def test_a_different_system_prompt_is_found_where_it_begins(self):
        diffs, _ = pc.compare(chat(system="You are TAi. Be brief."), anthropic(system="You are TAi. Be long."))
        self.assertEqual(len(diffs), 1)
        self.assertIn("system prompts differ", diffs[0])
        self.assertIn("character 16", diffs[0])                              # "You are TAi. Be " is 16 characters, then b against l

    def test_a_missing_tool_a_changed_description_and_a_changed_schema(self):
        other = [("alpha", "does alpha, differently", SCHEMA)]
        diffs, _ = pc.compare(chat(), anthropic(tools=other))
        self.assertTrue(any("tool beta only in H's request" in d for d in diffs))
        self.assertTrue(any("tool alpha: the descriptions differ" in d for d in diffs))
        changed = json.loads(json.dumps(SCHEMA))
        changed["properties"]["action"]["enum"] = ["a", "c"]
        diffs, _ = pc.compare(chat(), anthropic(tools=[("alpha", "does alpha", changed), TOOLS[1]]))
        self.assertEqual(len(diffs), 1)
        self.assertIn("$.properties.action.enum[1]", diffs[0])

    def test_key_order_inside_a_schema_does_not_matter_but_the_tool_order_is_reported(self):
        reordered = {"required": ["action"], "properties": {"n": {"type": "integer"}, "action": {"enum": ["a", "b"], "type": "string"}}, "type": "object"}
        diffs, _ = pc.compare(chat(), anthropic(tools=[("alpha", "does alpha", reordered), TOOLS[1]]))
        self.assertEqual(diffs, [])
        diffs, notes = pc.compare(chat(), anthropic(tools=list(reversed(TOOLS))))
        self.assertEqual(diffs, [])
        self.assertTrue(any("same order: NO" in n for n in notes))

    def test_schema_annotations_dropped_by_the_anthropic_conversion_are_a_note_not_a_difference(self):
        annotated = dict(SCHEMA, **{"$schema": "http://json-schema.org/draft-07/schema#", "title": "alphaArguments"})
        diffs, notes = pc.compare(chat(tools=[("alpha", "does alpha", annotated), TOOLS[1]]), anthropic())
        self.assertEqual(diffs, [])
        text = "\n".join(notes)
        self.assertIn("schema annotation $schema only in H's request, for 1 tool(s)", text)
        self.assertIn("schema annotation title only in H's request", text)

    def test_any_other_top_level_key_one_side_lacks_is_a_difference(self):
        strict = dict(SCHEMA, additionalProperties=False)
        diffs, _ = pc.compare(chat(tools=[("alpha", "does alpha", strict), TOOLS[1]]), anthropic())
        self.assertEqual(len(diffs), 1)
        self.assertIn("$.additionalProperties (only in H's)", diffs[0])
        diffs, _ = pc.compare(chat(), anthropic(tools=[("alpha", "does alpha", strict), TOOLS[1]]))
        self.assertIn("only in B's", diffs[0])

    def test_an_empty_required_list_against_none_is_a_note_and_a_message_id_is_not_a_difference(self):
        with_empty = dict(TOOLS[1][2], required=[])
        h = chat(tools=[TOOLS[0], ("beta", "does beta", TOOLS[1][2])], user='<message id="0fe1c42a-9a4b-4f10-bc77-cd1a2b3c4d5e">hi</message>')
        b = anthropic(tools=[TOOLS[0], ("beta", "does beta", with_empty)], user='<message id="a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d">hi</message>')
        diffs, notes = pc.compare(h, b)
        self.assertEqual(diffs, [])
        self.assertTrue(any("schema empty `required` list only in B's request, for 1 tool(s)" in n for n in notes))
        self.assertTrue(any("blanked: yes" in n for n in notes))
        full = dict(SCHEMA)
        diffs, _ = pc.compare(chat(), anthropic(tools=[("alpha", "does alpha", dict(full, required=[])), TOOLS[1]]))
        self.assertEqual(len(diffs), 1)                                                   # a non-empty `required` against an empty one is a real difference
        self.assertIn("$.required", diffs[0])

    def test_the_students_folder_name_with_the_models_alias_is_not_a_difference(self):
        mem = "## Recent conversation history\n[2026-12-02] s1_intro_a3_mock_1_a0_02231534: hi"
        diffs, notes = pc.compare(chat(user=mem), anthropic(user=mem.replace("_mock_", "_bdry_")))
        self.assertEqual(diffs, [])
        self.assertTrue(any("folder name blanked: yes" in n for n in notes))
        _, notes = pc.compare(chat(user=mem), anthropic(user=mem + " and more"))
        self.assertTrue(any("folder name blanked: NO" in n for n in notes))

    def test_no_tools_on_either_side_is_the_same(self):
        self.assertEqual(pc.compare(chat(tools=None), anthropic(tools=None))[0], [])

    def test_the_developer_role_and_list_content_count_as_the_system_prompt(self):
        h = chat()
        h["messages"][0] = {"role": "developer", "content": [{"type": "text", "text": "You are TAi."}]}
        self.assertEqual(pc.compare(h, anthropic())[0], [])


class TestCaptures(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def write(self, name, body, age=0):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(body, f)
        t = time.time() - age
        os.utime(path, (t, t))

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pc.main(list(args))
        return code, out.getvalue()

    def test_the_newest_request_with_that_many_tools_is_taken(self):
        self.write("1-a.json", chat(system="old persona"), age=100)
        self.write("2-b.json", chat(), age=10)
        self.write("3-c.json", chat(tools=None, system="no tools"), age=5)
        self.write("4-d.json", anthropic(), age=1)
        code, text = self.run_main("--dir", self.dir, "--ntools", "2")
        self.assertEqual(code, 0, text)
        self.assertIn("SAME", text)
        self.assertIn("2-b.json", text)

    def test_exit_status_one_and_the_differences_listed(self):
        self.write("2-b.json", chat(system="persona one"))
        self.write("4-d.json", anthropic(system="persona two"))
        code, text = self.run_main("--dir", self.dir)
        self.assertEqual(code, 1)
        self.assertIn("DIFFERENT", text)

    def test_a_missing_alias_says_what_to_do(self):
        self.write("2-b.json", chat())
        code, text = self.run_main("--dir", self.dir)
        self.assertEqual(code, 2)
        self.assertIn("ARCH_CAPTURE=1", text)

    def test_two_files_can_be_compared_directly(self):
        a, b = os.path.join(self.dir, "h.json"), os.path.join(self.dir, "b.json")
        for path, body in ((a, chat()), (b, anthropic())):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(body, f)
        self.assertEqual(self.run_main("--files", a, b)[0], 0)


if __name__ == "__main__":
    unittest.main()
