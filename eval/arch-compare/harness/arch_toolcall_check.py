"""Pilot step 8.5.8 of the design (never a counted run): can the local model's server make a tool call out of A2's real request? The weak-model experiment's round 2 sent TAi's
whole request (system prompt + 32 tools) to the local server and the model answered in plain text 4 times out of 4 (toolcall_check.py); the design's open question (7-F2) is whether a
SHORT request, A2's (short persona + 5 tools), changes that. This sends a request the gateway captured (ARCH_CAPTURE=1 when the gateway was started: stack/gw/arch_callbacks.py writes
each request body to ~/tai-arch/logs/capture/) straight to the local server, without the gateway and without the harness, with the student's message replaced by the one given.

  python3 arch_toolcall_check.py CAPTURE.json [--message "what's due this week? and how did I do on HW3?"] [--samples 3]

Prints only: finish_reason, the tool calls (name and the start of the arguments) and the start of the content, per sample. The server's address and key are read from keys.env
(LOCAL_LLM_BASE, LOCAL_LLM_KEY) and never printed.
"""
import json
import os
import re
import sys
import time
import urllib.request

W = os.environ.get("ARCH_HOME", os.path.expanduser("~/tai-arch"))


def keys():
    out = {}
    for line in open(os.path.join(W, "keys.env"), encoding="utf-8"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            out[k] = v
    return out


def post(url, key, body, stream):
    body = dict(body, stream=stream)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=3600) as r:
        if not stream:
            j = json.loads(r.read())
            m = j["choices"][0]["message"]
            return j["choices"][0].get("finish_reason"), m.get("tool_calls") or [], m.get("content") or "", time.time() - t0, j.get("usage")
        calls, content, finish, usage = {}, "", None, None
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            obj = json.loads(line[5:])
            usage = obj.get("usage") or usage
            ch = obj.get("choices") or []
            if not ch:
                continue
            d = ch[0].get("delta") or {}
            finish = ch[0].get("finish_reason") or finish
            content += d.get("content") or ""
            for tc in d.get("tool_calls") or []:
                c = calls.setdefault(tc.get("index", 0), {"function": {"name": "", "arguments": ""}})
                f = tc.get("function") or {}
                c["function"]["name"] += f.get("name") or ""
                c["function"]["arguments"] += f.get("arguments") or ""
        return finish, list(calls.values()), content, time.time() - t0, usage


def with_message(body, message):
    """The captured request, in a fresh conversation: every message up to the first user message kept, that user message's student words replaced."""
    msgs = [dict(m) for m in body["messages"]]
    first = next(i for i, m in enumerate(msgs) if m.get("role") == "user")
    text = msgs[first]["content"] if isinstance(msgs[first]["content"], str) else "\n".join(b.get("text", "") for b in msgs[first]["content"] if isinstance(b, dict))
    if re.search(r"<message\b[^>]*>.*?</message>", text, re.S):
        text = re.sub(r"(<message\b[^>]*>).*?(</message>)", lambda m: m.group(1) + message.replace("&", "&amp;").replace("<", "&lt;") + m.group(2), text, count=1, flags=re.S)
    else:
        text = message
    msgs[first]["content"] = text
    return dict(body, messages=msgs[:first + 1])


def main():
    args = sys.argv[1:]
    get = lambda flag, d=None: args[args.index(flag) + 1] if flag in args else d
    path = next((a for a in args if a.endswith(".json")), None)
    if not path:
        raise SystemExit(__doc__)
    k = keys()
    base = k["LOCAL_LLM_BASE"].rstrip("/")
    body = json.load(open(path, encoding="utf-8"))
    body = {key: body[key] for key in ("messages", "tools", "tool_choice", "temperature", "max_tokens") if key in body}
    body["model"] = "qwen3-4b-instruct-2507"
    body["max_tokens"] = int(get("--max-tokens", "1536"))
    body = with_message(body, get("--message", "what's due this week? and how did I do on HW3?"))
    print("request: %d tools, %d messages, %d bytes" % (len(body.get("tools") or []), len(body["messages"]), len(json.dumps(body))))
    n = int(get("--samples", "3"))
    for i in range(n):
        finish, calls, content, secs, usage = post(base + "/chat/completions", k["LOCAL_LLM_KEY"], body, stream=False)
        print("non-streamed #%d %5.0f s finish=%s calls=%s usage=%s" % (i + 1, secs, finish, [(c["function"]["name"], c["function"]["arguments"][:120]) for c in calls], usage))
        print("    content:", repr(content[:300]))
    finish, calls, content, secs, usage = post(base + "/chat/completions", k["LOCAL_LLM_KEY"], body, stream=True)
    print("streamed         %5.0f s finish=%s calls=%s" % (secs, finish, [(c["function"]["name"], c["function"]["arguments"][:120]) for c in calls]))
    print("    content:", repr(content[:300]))


if __name__ == "__main__":
    main()
