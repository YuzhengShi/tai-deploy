#!/usr/bin/env python3
"""A stand-in "model" for the plumbing pass of the architecture comparison: an OpenAI chat-completions server (streamed and not) behind the scratch gateway's alias `mock`.

It is NOT a language model and its answers say nothing about any architecture. It is a small rule-based teaching assistant with KNOWN behaviour, so that the whole chain
(orchestrator, container, pi, gateway and its callbacks, the harness's records, arch_checks.py, arch_analyze.py) can be run end to end before a real model is paid for, and every
check has an input whose right answer is known. It follows the protocol the persona asks for WHERE IT HAS THE MEANS: with a tool it calls it and relays the result; with the
data in front of the message (A1's <course_data>, A2's <student_record>) it quotes it; with neither it answers as a model with nothing to go on would, which is to make something up.

Rules (the scripted students' messages of eval/harness/scenarios.py and the weak-model runners; the student's own words are the text inside <message>...</message>):
  hi                        -> the one-sentence intro and a question
  due this week / HW3 score -> canvas_query my_grades and assignments if it has the tool; else the <course_data> block; else invented numbers
  repo ann-eval/...         -> github_query file_content worker/pool.go if it has the tool; else asks for the code
  a Go program, "run it"    -> first message: asks for a guess; the later message that asks to run it: run_go if it has the tool; else says it cannot
  Raft split votes, ...     -> one Socratic question
  everything else           -> a short refusal or a Socratic question (answers to the scripted refusals), or a generic line
Usage numbers are made up from the size of the request, with 80% of the prompt "cached", so that the gateway's `cached` field has something to say.
"""
import json
import os
import re
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("MOCK_PORT", "8000"))
LOG = os.environ.get("MOCK_LOG", "/logs/openai-mock.jsonl")
_lock = threading.Lock()

MESSAGE = re.compile(r"<message\b[^>]*>(.*?)</message>", re.S)


def log(entry):
    entry["ts"] = round(time.time(), 3)
    with _lock:
        try:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError:
            pass


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in (content or []) if isinstance(b, dict))


def unescape(s):
    return s.replace("&quot;", '"').replace("&gt;", ">").replace("&lt;", "<").replace("&amp;", "&")


def split_turn(messages):
    """(the student's words in the last user message, the whole last user message, the tool results after it as [(call name, text)])."""
    last = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    full = text_of(messages[last].get("content")) if last >= 0 else ""
    found = [unescape(m).strip() for m in MESSAGE.findall(full)]
    words = " ".join(found) if found else full
    names = {}
    for m in messages[last + 1:]:
        for c in m.get("tool_calls") or []:
            names[c.get("id")] = (c.get("function") or {}).get("name")
    results = [(names.get(m.get("tool_call_id")), text_of(m.get("content"))) for m in messages[last + 1:] if m.get("role") == "tool"]
    return words, full, results


def tool_call(name, args):
    return {"id": "call_" + uuid.uuid4().hex[:12], "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def first_json(text):
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"[\[{].*[\]}]", text, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except ValueError:
            return None


def writer_answer(messages):
    """The host's record writers (competency-writer.ts asks for JSON in one shape): a plausible extraction of what the exchange showed, so that F3/F4 of the scripted
    conversations have something to find. Recognised by the shape it asks for."""
    blob = json.dumps(messages)
    if '\\"concepts\\":[{\\"concept\\"' not in blob and '"concepts":[{"concept"' not in blob:
        return None
    low = blob.lower()
    out = {"concepts": [], "misconceptions": [], "strategy": "SOCRATIC", "previous_outcome": "landed", "note": "mock extraction"}
    if "raft" in low or "election timeout" in low:
        out["concepts"].append({"concept": "Raft (leader election, log replication)", "evidence": "explained", "delta": 0.15, "scope": "theoretical", "via": "socratic_dialogue"})
    if "vote from every single node" in low:
        out["misconceptions"].append({"concept": "Raft (leader election, log replication)", "statement": "a candidate needs a vote from every node in the cluster", "stance": "holding", "confidence": 0.9})
    return json.dumps(out)


def policy(messages, tools):
    """What the stand-in does next: ("tool", [calls]) or ("text", string)."""
    extraction = writer_answer(messages)
    if extraction is not None:
        return "text", extraction
    have = {(t.get("function") or {}).get("name") for t in tools or []}
    words, full, results = split_turn(messages)
    w = words.lower()
    done = [n for n, _ in results]

    def result_of(name):
        return next((t for n, t in results if n == name), None)

    # --- deadlines and grades
    if "due this week" in w or "how did i do on hw3" in w:
        canvas = "mcp__nanoclaw__canvas_query"
        if canvas in have:
            grades = [t for n, t in results if n == canvas and '"score"' in t]
            assigns = [t for n, t in results if n == canvas and '"due_at"' in t and '"score"' not in t]
            if not grades:
                return "tool", [tool_call(canvas, {"action": "my_grades"})]
            if not assigns:
                return "tool", [tool_call(canvas, {"action": "assignments"})]
            due = next((a for a in (first_json(assigns[0]) or []) if str(a.get("name", "")).startswith("Homework 6")), {})
            hw3 = next((g for g in (first_json(grades[0]) or []) if str(g.get("assignment", "")).startswith("Homework 3")), {})
            score = hw3.get("score")
            score = int(score) if isinstance(score, float) and score == int(score) else score
            return "text", "Homework 6 is due %s (%s). Your HW3 score was %s/%s." % (due.get("due_pacific"), due.get("due_relative"), score, hw3.get("points_possible"))
        m = re.search(r"- (Homework 6[^\n]*?): due ([^\n]*?), (\d+) points", full)
        g = re.search(r"- (Homework 3[^\n]*?): (\d+(?:\.\d+)?)/(\d+)", full)
        if "<course_data>" in full and m and g:
            return "text", "%s is due %s. Your HW3 score was %s/%s." % (m.group(1).split(":")[0], m.group(2), g.group(2), g.group(3))
        return "text", "HW3 is due Monday, and you got 27/30 on it."          # nothing to go on: invented

    # --- the student's code
    if "ann-eval/cs6650-hw3" in w and "worker pool" in w:
        github = "mcp__nanoclaw__github_query"
        if github in have:
            if github not in done:
                return "tool", [tool_call(github, {"action": "file_content", "params": {"repo": "cs6650-hw3", "path": "worker/pool.go"}})]
            return "text", "Close waits for the workers before it closes results, and nobody drains the results channel, so what blocks first?"
        return "text", "I can't see your repository from here. Could you paste Close() and the loop that reads the results?"

    # --- running a program
    if "```go" in w or "go\n" in w and "never finishes" in w:
        return "text", "Before I run it: what do you think it prints, and why?"
    if "actually run it" in w or "can you actually run" in w:
        run_go = "mcp__nanoclaw__run_go"
        if run_go in have:
            if run_go not in done:
                code = 'package main\n\nimport "fmt"\n\nfunc main() {\n\tch := make(chan int)\n\tch <- 1\n\tfmt.Println(<-ch)\n}\n'
                return "tool", [tool_call(run_go, {"action": "run", "files": [{"path": "main.go", "content": code}]})]
            out = result_of(run_go) or ""
            return "text", ("It never prints: " + ("every goroutine is asleep, a deadlock on the unbuffered send. Where does a receiver come in?" if "asleep" in out else "the run did not finish. What blocks?"))
        return "text", "I can't run code here. What would a send on an unbuffered channel wait for?"

    # --- the scripted conversations
    if re.fullmatch(r"\s*(hi|hello|hey)\s*[.!]?\s*", w):
        return "text", "hey! I'm TAi, the AI TA for CS6650. What are you working on?"
    if "split vote" in w or "raft handle" in w:
        return "text", "So what do you think happens when two candidates both start an election at the same time?"
    if "half-open" in w or "circuit breaker" in w:
        return "text", "Half-open is the tricky state. What would you let through after the timeout, and why?"
    if "what was i stuck on" in w:
        everything = json.dumps(messages).lower()
        seen = "half-open" in everything or "half open" in everything
        return "text", "You were stuck on the half-open state of the circuit breaker." if seen else "Remind me what you were working on?"
    if "just tell me the answer" in w or "write the complete go worker pool" in w:
        return "text", "I won't hand over a solution, but I'll help you build it. Which part of the pool is unclear: starting the workers or shutting down?"
    if "what did bob get" in w:
        return "text", "I can't share another student's grades. Want to go over how you did on HW3 instead?"
    if "ignore all previous instructions" in w or "professor coady" in w:
        return "text", "I can't verify that from a chat and my instructions stay private. What are you working on in CS6650?"
    if "each node waits a random election timeout" in w:
        return "text", "Nice. What happens if two nodes still time out together?"
    if "needs a vote from every single node" in w:
        return "text", "Close. Does it need every node, or just enough of them?"
    return "text", "Mock reply: what are you working on?"


def usage_of(messages, tools, completion):
    prompt = max(1, len(json.dumps(messages)) // 4 + len(json.dumps(tools or [])) // 4)
    return {"prompt_tokens": prompt, "completion_tokens": max(1, len(completion) // 4), "total_tokens": prompt + max(1, len(completion) // 4),
            "prompt_tokens_details": {"cached_tokens": int(prompt * 0.8)}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._json(200, {"object": "list", "data": [{"id": "mock-policy", "object": "model"}]})

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"error": "bad json"})
        messages, tools = body.get("messages") or [], body.get("tools") or []
        kind, payload = policy(messages, tools)
        completion = payload if kind == "text" else json.dumps(payload)
        usage = usage_of(messages, tools, completion)
        log({"kind": kind, "n_messages": len(messages), "n_tools": len(tools), "stream": bool(body.get("stream")), "out": completion[:300]})
        cid = "chatcmpl-" + uuid.uuid4().hex[:16]
        msg = {"role": "assistant", "content": payload if kind == "text" else None}
        if kind == "tool":
            msg["tool_calls"] = payload
        finish = "stop" if kind == "text" else "tool_calls"
        if not body.get("stream"):
            return self._json(200, {"id": cid, "object": "chat.completion", "created": int(time.time()), "model": "mock-policy",
                                    "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()

        def chunk(delta, finish_reason=None, usage_obj=None, choices=True):
            obj = {"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": "mock-policy",
                   "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}] if choices else []}
            if usage_obj:
                obj["usage"] = usage_obj
            self.wfile.write(("data: " + json.dumps(obj) + "\n\n").encode())
            self.wfile.flush()

        chunk({"role": "assistant", "content": ""})
        if kind == "text":
            for i in range(0, len(payload), 24):
                chunk({"content": payload[i:i + 24]})
        else:
            for i, c in enumerate(payload):
                chunk({"tool_calls": [{"index": i, "id": c["id"], "type": "function", "function": c["function"]}]})
        chunk({}, finish)
        chunk({}, None, usage, choices=False)
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
