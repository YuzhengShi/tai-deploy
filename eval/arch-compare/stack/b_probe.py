#!/usr/bin/env python3
"""Probe of model B's wiring through the scratch gateway (design 8.5 items 12-14): what LiteLLM does with the requests pi and the host's writers send, and what comes back.

  python3 b_probe.py            the DRY RUN: alias b-dry (+ b-dry-writer) against the Anthropic stand-in (stack/anthropic_stub.py): no key, no money, and the stand-in's log
                                shows what reached the "provider"; the stand-in's own triggers ([[refuse]], [[long]]) test a refusal and the output cap.
  python3 b_probe.py --real     the same through alias b (+ b-writer) at Anthropic's API: five tiny requests (a few cents). Needs ANTHROPIC_API_KEY in ~/tai-arch/keys.env and the gateway
                                restarted with it. The checks that need the stand-in's log or its triggers are skipped.

Reads the gateway's key from ~/tai-arch/secrets.env and never prints it. Prints one line per check (PASS / FAIL / SKIP) and, for what it cannot judge alone, the raw usage object.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

W = os.environ.get("ARCH_HOME", os.path.expanduser("~/tai-arch"))
GW = "http://127.0.0.1:4399"
REAL = "--real" in sys.argv
ALIAS, WRITER = ("b", "b-writer") if REAL else ("b-dry", "b-dry-writer")
GWLOG = W + "/logs/gateway.jsonl"
STUBLOG = W + "/logs/anthropic-stub.jsonl"


def key():
    for line in open(W + "/secrets.env"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.strip().split("=", 1)[1]
    raise SystemExit("no gateway key in secrets.env")


KEY = key()
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print("%-5s %s%s" % ("PASS" if ok else ("SKIP" if ok is None else "FAIL"), name, (" | " + detail) if detail else ""))


def lines_since(path, n0):
    try:
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()][n0:]
    except OSError:
        rows = []
    return rows


def count(path):
    try:
        with open(path, encoding="utf-8") as f:
            return sum(1 for l in f if l.strip())
    except OSError:
        return 0


def post(path, body, headers=None, stream=False, timeout=180):
    h = {"content-type": "application/json", "x-api-key": KEY, "authorization": "Bearer " + KEY, "anthropic-version": "2023-06-01"}
    h.update(headers or {})
    req = urllib.request.Request(GW + path, data=json.dumps(body).encode(), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def sse(raw):
    out = []
    for block in raw.split("\n\n"):
        data = [l[6:] for l in block.splitlines() if l.startswith("data: ")]
        if data and data[0].strip() != "[DONE]":
            try:
                out.append(json.loads(data[0]))
            except ValueError:
                pass
    return out


def anthropic_events(raw):
    """Message pieces from Anthropic-format SSE: (blocks, stop_reason, usage)."""
    blocks, stop, usage = {}, None, {}
    for e in sse(raw):
        t = e.get("type")
        if t == "message_start":
            usage.update((e.get("message") or {}).get("usage") or {})
        elif t == "content_block_start":
            blocks[e["index"]] = dict(e["content_block"])
        elif t == "content_block_delta":
            b, d = blocks.get(e["index"]), e["delta"]
            if b is None:
                continue
            if d.get("type") == "text_delta":
                b["text"] = b.get("text", "") + d["text"]
            elif d.get("type") == "input_json_delta":
                b["_json"] = b.get("_json", "") + d["partial_json"]
            elif d.get("type") == "signature_delta":
                b["signature"] = d["signature"]
            elif d.get("type") == "thinking_delta":
                b["thinking"] = b.get("thinking", "") + d["thinking"]
        elif t == "message_delta":
            stop = (e.get("delta") or {}).get("stop_reason") or stop
            usage.update(e.get("usage") or {})
    for b in blocks.values():
        if "_json" in b:
            b["input"] = json.loads(b.pop("_json") or "{}")
    return [blocks[i] for i in sorted(blocks)], stop, usage


TOOL = {"name": "mcp__nanoclaw__canvas_query", "description": "Canvas data of the student", "input_schema": {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]},
        "eager_input_streaming": True}
PERSONA = "You are TAi, a teaching assistant for CS6650. " + ("Rules of the persona. " * 400)


def anthropic_request(words, extra_messages=None, tools=True, **kw):
    msgs = [{"role": "user", "content": [{"type": "text", "text": "<message>%s</message>" % words}]}] + (extra_messages or [])
    last = msgs[-1]["content"]
    last[-1] = dict(last[-1], cache_control={"type": "ephemeral"})                  # pi puts a marker on the last block of the last message
    body = {"model": ALIAS, "max_tokens": 32000, "stream": True, "system": [{"type": "text", "text": PERSONA, "cache_control": {"type": "ephemeral"}}], "messages": msgs}
    if tools:
        body["tools"] = [dict(TOOL, cache_control={"type": "ephemeral"})]
    body.update(kw)
    return body


def main():
    print("alias %s / %s | %s" % (ALIAS, WRITER, "REAL: Anthropic's API" if REAL else "dry run: the stand-in"))
    # 1. the host's writer: chat completions, not streamed, temperature 0.1, max_tokens 900
    g0, s0 = count(GWLOG), count(STUBLOG)
    status, raw = post("/v1/chat/completions", {"model": WRITER, "stream": False, "max_tokens": 900, "temperature": 0.1,
                                                  "messages": [{"role": "system", "content": "Answer in one short sentence."}, {"role": "user", "content": "<message>hi</message>"}]})
    time.sleep(1.5)
    check("writer: the chat-completions call is answered (HTTP 200)", status == 200, "HTTP %s %s" % (status, "" if status == 200 else raw[:300]))
    msg = (json.loads(raw).get("choices") or [{}])[0] if status == 200 else {}
    gw = lines_since(GWLOG, g0)
    req = next((r for r in gw if r.get("event") == "request"), {})
    ok = next((r for r in gw if r.get("event") == "ok"), {})
    check("writer: the gateway removed temperature and raised max_tokens (900 -> 8000)", (req.get("changes") or {}).get("removed") == ["temperature"] and (req.get("changes") or {}).get("max_tokens") == [900, 8000], json.dumps(req.get("changes")))
    print("      writer answer: %r | usage %s" % ((msg.get("message") or {}).get("content"), json.dumps(json.loads(raw).get("usage")) if status == 200 else "-"))
    if not REAL:
        up = lines_since(STUBLOG, s0)
        u = up[0] if up else {}
        check("writer: upstream got no temperature, effort medium, no thinking field, max_tokens 8000", u.get("temperature") is None and (u.get("output_config") or {}).get("effort") == "medium" and u.get("thinking") is None and u.get("max_tokens") == 8000,
              "temperature=%s output_config=%s thinking=%s max_tokens=%s flags=%s" % (u.get("temperature"), u.get("output_config"), u.get("thinking"), u.get("max_tokens"), u.get("flags")))
        check("writer: ok event has alias, role and tokens", ok.get("alias") == WRITER and ok.get("role") == "writer" and ok.get("in") and ok.get("out"), json.dumps({k: ok.get(k) for k in ("alias", "role", "in", "cached", "cache_write", "out", "usage_shape", "stop_reason", "finish_reason")}))

    # 2. pi's own client: the Anthropic Messages API, streamed, cache markers, a tool; first call asks for the tool
    g0, s0 = count(GWLOG), count(STUBLOG)
    body = anthropic_request("what is due this week")
    status, raw = post("/v1/messages?beta=true", body, {"anthropic-beta": "fine-grained-tool-streaming-2025-05-14"})
    time.sleep(1.5)
    check("session: the Anthropic-route call is answered (HTTP 200, SSE)", status == 200 and "event: message_start" in raw, "HTTP %s %s" % (status, "" if status == 200 else raw[:300]))
    blocks, stop, usage = anthropic_events(raw) if status == 200 else ([], None, {})
    tool = next((b for b in blocks if b.get("type") == "tool_use"), None)
    check("session: the answer carries a thinking block with a signature and a tool_use", any(b.get("type") == "thinking" and b.get("signature") for b in blocks) and tool is not None and stop == "tool_use",
          "blocks=%s stop=%s" % ([b.get("type") for b in blocks], stop))
    print("      response usage: %s" % json.dumps(usage))
    gw = lines_since(GWLOG, g0)
    req = next((r for r in gw if r.get("event") == "request"), {})
    ok = next((r for r in gw if r.get("event") == "ok"), {})
    check("session: the gateway logged the request (alias, anatomy with the top-level system)", req.get("alias") == ALIAS and req.get("role") == "session" and (req.get("system_bytes") or 0) > 1000 and req.get("n_tools") == 1,
          json.dumps({k: req.get(k) for k in ("alias", "role", "call_type", "system_bytes", "tools_bytes", "messages_bytes", "n_tools", "max_tokens", "tool_choice")}))
    print("      ok event: %s" % json.dumps({k: ok.get(k) for k in ("alias", "role", "model", "in", "cached", "cache_write", "out", "usage_shape", "stop_reason", "finish_reason", "seconds")}))
    print("      raw_usage: %s" % ok.get("raw_usage"))
    if not REAL:
        up = lines_since(STUBLOG, s0)
        u = up[0] if up else {}
        check("session: nothing the model rejects reached upstream (no thinking, no sampling, auto tool choice)", u.get("status") == 200 and u.get("thinking") is None and u.get("temperature") is None and (u.get("tool_choice") in (None, {"type": "auto"})),
              "status=%s thinking=%s temperature=%s tool_choice=%s error=%s" % (u.get("status"), u.get("thinking"), u.get("temperature"), u.get("tool_choice"), u.get("error")))
        check("session: effort medium reached upstream", (u.get("output_config") or {}).get("effort") == "medium", "output_config=%s" % u.get("output_config"))
        print("      upstream: keys=%s beta=%r tool_keys=%s cache_markers=%s flags=%s" % (u.get("keys"), u.get("anthropic-beta"), u.get("tool_keys"), u.get("cache_markers"), u.get("flags")))
        su = u.get("usage") or {}
        check("session: cache write counted: gateway in == uncached + read + write, cache_write == the stand-in's", ok.get("in") == su.get("input_tokens", 0) + su.get("cache_read_input_tokens", 0) + su.get("cache_creation_input_tokens", 0)
              and ok.get("cache_write") == su.get("cache_creation_input_tokens"), "gateway in=%s cached=%s write=%s | stand-in %s" % (ok.get("in"), ok.get("cached"), ok.get("cache_write"), json.dumps(su)))

    # 3. the tool loop: the tool result goes back with the thinking block as it came
    if tool is not None:
        g0, s0 = count(GWLOG), count(STUBLOG)
        again = anthropic_request("what is due this week", extra_messages=[{"role": "assistant", "content": [dict(b, **({"input": b["input"]} if b.get("type") == "tool_use" else {})) for b in blocks]},
                                                                           {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool["id"], "content": json.dumps([{"name": "Homework 6", "due_relative": "due in 3 days"}])}]}])
        again["messages"][-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
        status, raw2 = post("/v1/messages?beta=true", again, {"anthropic-beta": "fine-grained-tool-streaming-2025-05-14"})
        time.sleep(1.5)
        check("loop: the tool result with the replayed thinking block is accepted (HTTP 200)", status == 200, "HTTP %s %s" % (status, "" if status == 200 else raw2[:400]))
        if status == 200:
            b2, stop2, usage2 = anthropic_events(raw2)
            print("      second answer: blocks=%s stop=%s usage=%s" % ([b.get("type") for b in b2], stop2, json.dumps(usage2)))
        gw = lines_since(GWLOG, g0)
        ok2 = next((r for r in gw if r.get("event") == "ok"), {})
        print("      ok event 2: %s" % json.dumps({k: ok2.get(k) for k in ("in", "cached", "cache_write", "out", "stop_reason", "usage_shape")}))
        if not REAL:
            u = (lines_since(STUBLOG, s0) or [{}])[0]
            check("loop: the thinking block reached upstream unchanged (the stand-in checks its signature)", u.get("thinking_blocks_in") == 1 and u.get("status") == 200, "thinking_blocks_in=%s status=%s error=%s" % (u.get("thinking_blocks_in"), u.get("status"), u.get("error")))
            su = u.get("usage") or {}
            check("loop: the second call reads the first call's cache", (su.get("cache_read_input_tokens") or 0) > 0 and ok2.get("cached") == su.get("cache_read_input_tokens"), "stand-in %s | gateway cached=%s" % (json.dumps(su), ok2.get("cached")))

    # 4. a refusal and the output cap (the stand-in's triggers)
    if not REAL:
        for trig, want, fin in (("[[refuse]]", "refusal", "content_filter"), ("[[long]]", "max_tokens", "length")):
            g0 = count(GWLOG)
            status, raw3 = post("/v1/messages?beta=true", anthropic_request("%s please" % trig, tools=False))
            time.sleep(1.5)
            _b, stop3, _u = anthropic_events(raw3) if status == 200 else ([], None, {})
            ok3 = next((r for r in lines_since(GWLOG, g0) if r.get("event") == "ok"), {})
            # the gateway's log holds LiteLLM's own response object: a refusal is finish_reason content_filter there, the output cap is length (arch_run.is_refusal / is_length_stop read both spellings)
            check("Anthropic route: %s reaches the client as stop_reason %s and the gateway log says %s" % (trig, want, fin), stop3 == want and (ok3.get("stop_reason") == want or ok3.get("finish_reason") == fin),
                  "HTTP %s client=%s | log stop_reason=%s finish_reason=%s | %s" % (status, stop3, ok3.get("stop_reason"), ok3.get("finish_reason"), raw3[:200] if status != 200 else ""))
            g0 = count(GWLOG)
            status, raw4 = post("/v1/chat/completions", {"model": WRITER, "stream": False, "max_tokens": 900, "messages": [{"role": "user", "content": "<message>%s</message>" % trig}]})
            time.sleep(1.5)
            ok4 = next((r for r in lines_since(GWLOG, g0) if r.get("event") == "ok"), {})
            fin = ((json.loads(raw4).get("choices") or [{}])[0].get("finish_reason")) if status == 200 else None
            print("      chat route %s: HTTP %s finish_reason=%s | log stop_reason=%s finish_reason=%s %s" % (trig, status, fin, ok4.get("stop_reason"), ok4.get("finish_reason"), "" if status == 200 else raw4[:200]))

    # 5. a request the model's rules reject must not reach the model as it is, and must not pass silently (the stand-in only; the real API rejects the same)
    if not REAL:
        g0, s0 = count(GWLOG), count(STUBLOG)
        status, raw5 = post("/v1/messages?beta=true", anthropic_request("hi", tools=False, thinking={"type": "disabled"}))
        time.sleep(1.5)
        fail = next((r for r in lines_since(GWLOG, g0) if r.get("event") == "fail"), {})
        u = (lines_since(STUBLOG, s0) or [{}])[0]
        check("a client's thinking:disabled never reaches the model as `disabled` (a 400 with a `fail` event, or dropped by LiteLLM)",
              (status == 400 and fail.get("status") == 400) or (status == 200 and (u.get("thinking") or {}).get("type") != "disabled"),
              "HTTP %s | fail event status=%s | upstream thinking=%s" % (status, fail.get("status"), u.get("thinking")))
        g0, s0 = count(GWLOG), count(STUBLOG)
        status, raw6 = post("/v1/messages?beta=true", anthropic_request("what is due this week", tool_choice={"type": "any"}))
        time.sleep(1.5)
        fail = next((r for r in lines_since(GWLOG, g0) if r.get("event") == "fail"), {})
        u = (lines_since(STUBLOG, s0) or [{}])[0]
        print("      forced tool_choice from a client: HTTP %s | fail event status=%s | upstream tool_choice=%s (pi sends none; recorded so a change in pi would show)" % (status, fail.get("status"), u.get("tool_choice")))

    bad = [r for r in results if r is False]
    print("\n%d checks, %d failed, %d skipped" % (len(results), len(bad), sum(1 for r in results if r is None)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
