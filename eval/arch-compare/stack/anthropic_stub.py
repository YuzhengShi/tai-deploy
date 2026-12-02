#!/usr/bin/env python3
"""A stand-in for Anthropic's Messages API, for the DRY RUN of model B's wiring (eval/arch-compare/README.md; design 11.1). Never a cell of the experiment, never a model.

What it is for: model B (Claude Opus 5.5) costs real money and has rules a local model does not (thinking cannot be switched off, no sampling parameters, no forced tool choice,
thinking blocks bound to the conversation that made them, a `refusal` stop reason, cache tokens counted apart from `input_tokens`). Before the owner's key is typed, the whole
chain (orchestrator, container, pi's Anthropic client, the gateway and what LiteLLM makes of each request, the callbacks, the harness's records) can be run against this server and
the REQUESTS that arrive can be read. It answers with the rule-based policy of openai_mock.py (the same known behaviour), dressed as Anthropic's responses: an empty `thinking`
block with a signature first (the default `display: "omitted"`), then text or `tool_use` blocks; streamed (Server-Sent Events, Anthropic's event names) or not.

It REJECTS what the documented Claude Opus 5.5 rejects, with HTTP 400 and Anthropic's error shape, so that a request LiteLLM or pi would get wrong fails here and not on the invoice:
  thinking.type disabled / enabled (only adaptive); temperature, top_p, top_k; tool_choice any / tool; an assistant message last (prefill); an empty text block; a tool_use without
  its tool_result in the next message; a thinking block whose signature does not fit the conversation before it (the prefix check); a model name other than claude-opus-5-5.
It FLAGS (logs, does not reject) what the owner should look at: top-level or tool keys it does not know, `fallbacks`, a beta header, `cache_control` markers' count.
Cache tokens are SIMULATED from the markers (ceil(bytes/4) tokens per prefix, 512 minimum): a prefix up to a `cache_control` marker seen before is a read, a new one is a write.
Triggers for the tests: [[refuse]] in the student's words -> stop_reason "refusal" with stop_details; [[long]] -> stop_reason "max_tokens".
Numbers are made up from sizes. Nothing here says anything about how the real model behaves.
"""
import hashlib
import json
import math
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openai_mock as om  # noqa: E402  the same rule-based policy

PORT = int(os.environ.get("STUB_PORT", "8000"))
LOG = os.environ.get("STUB_LOG", "/logs/anthropic-stub.jsonl")
BODIES = os.environ.get("STUB_BODIES", "/logs/anthropic-stub-bodies.jsonl")
MODEL = "claude-opus-5-5"
MIN_CACHE_TOKENS = 512
KNOWN_TOP = {"model", "messages", "max_tokens", "system", "tools", "tool_choice", "stream", "metadata", "thinking", "output_config", "stop_sequences", "service_tier",
             "cache_control", "container", "mcp_servers", "context_management"}
KNOWN_TOOL = {"name", "description", "input_schema", "cache_control", "eager_input_streaming", "strict", "type"}
_lock = threading.Lock()
CACHE = {}          # prefix hash -> tokens


def write(path, entry):
    entry["ts"] = round(time.time(), 3)
    with _lock:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass


def canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def without_cc(obj):
    """The same value without `cache_control` keys (markers are not part of what a thinking block is bound to)."""
    if isinstance(obj, dict):
        return {k: without_cc(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [without_cc(v) for v in obj]
    return obj


def blocks_of(content):
    return [{"type": "text", "text": content}] if isinstance(content, str) else [b for b in (content or []) if isinstance(b, dict)]


def system_text(body):
    s = body.get("system")
    return s if isinstance(s, str) else "\n".join(b.get("text", "") for b in (s or []) if isinstance(b, dict))


def tools_canon(body):
    return canon(sorted((without_cc({k: v for k, v in t.items() if k in ("name", "description", "input_schema")}) for t in body.get("tools") or [] if isinstance(t, dict)),
                        key=lambda t: t.get("name", "")))


def messages_for_prefix(messages):
    """Messages as the signature binds them: cache markers and thinking blocks out."""
    out = []
    for m in messages:
        out.append({"role": m.get("role"), "content": [without_cc(b) for b in blocks_of(m.get("content")) if b.get("type") not in ("thinking", "redacted_thinking")]})
    return out


def prefix_hash(body, upto):
    """What a thinking block placed after messages[:upto] is bound to: the system prompt, the set of tools and every message before it."""
    return hashlib.sha256((system_text(body) + "\n" + tools_canon(body) + "\n" + canon(messages_for_prefix((body.get("messages") or [])[:upto]))).encode("utf-8")).hexdigest()


def signature_of(h):
    return "Ep" + h[:56]


def tokens_of(text):
    return max(1, math.ceil(len(text.encode("utf-8")) / 4))


def segments(body):
    """The request in the order the cache sees it (tools, system, messages): [(text, has_marker)]."""
    segs = []
    tools = [t for t in body.get("tools") or [] if isinstance(t, dict)]
    if tools:
        segs.append((canon([without_cc(t) for t in tools]), "cache_control" in tools[-1]))
    system = body.get("system")
    for b in ([{"type": "text", "text": system}] if isinstance(system, str) else [b for b in (system or []) if isinstance(b, dict)]):
        segs.append((canon(without_cc(b)), "cache_control" in b))
    for m in body.get("messages") or []:
        for b in blocks_of(m.get("content")):
            if b.get("type") in ("thinking", "redacted_thinking"):
                continue
            segs.append((m.get("role", "") + canon(without_cc(b)), "cache_control" in b))
    return segs


def simulate_cache(body, store=None):
    """-> (input_tokens, cache_creation, cache_read, markers): the prefix up to a marker seen before is a read; the rest up to the last marker is a write; the rest is input."""
    store = CACHE if store is None else store
    segs = segments(body)
    total = sum(tokens_of(t) for t, _ in segs)
    acc, hasher, points = 0, hashlib.sha256(), []
    for text, marked in segs:
        hasher.update(text.encode("utf-8"))
        acc += tokens_of(text)
        if marked:
            points.append((hasher.hexdigest(), acc))
    read = creation = 0
    for h, t in reversed(points):
        if t >= MIN_CACHE_TOKENS and h in store:
            read = store[h]
            break
    if points and points[-1][1] >= MIN_CACHE_TOKENS:
        creation = max(0, points[-1][1] - read)
    for h, t in points:
        if t >= MIN_CACHE_TOKENS:
            store[h] = t
    return max(0, total - read - creation), creation, read, len(points)


# ------------------------------------------------------------------------------------------------ what the real API would reject

def check(body, headers):
    """-> (flags, error): error is (status, type, message) or None; flags are things to look at."""
    flags = []
    if not (headers.get("x-api-key") or headers.get("authorization")):
        return flags, (401, "authentication_error", "x-api-key header is required")
    if not isinstance(body, dict):
        return flags, (400, "invalid_request_error", "the body must be a JSON object")
    if body.get("model") != MODEL:
        return flags, (404, "not_found_error", "model: %s" % body.get("model"))
    for k in body:
        if k not in KNOWN_TOP:
            flags.append("top-level key %s" % k)
    if "fallbacks" in body:
        flags.append("fallbacks")
    if not isinstance(body.get("max_tokens"), int) or body["max_tokens"] < 1:
        return flags, (400, "invalid_request_error", "max_tokens: Field required")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return flags, (400, "invalid_request_error", "messages: Field required")
    th = body.get("thinking")
    if isinstance(th, dict) and th.get("type") != "adaptive":
        return flags, (400, "invalid_request_error", '"thinking.type.%s" is not supported for this model. Use "thinking.type.adaptive" and "output_config.effort" to control thinking behavior.' % th.get("type"))
    for k in ("temperature", "top_p", "top_k"):
        if k in body:
            return flags, (400, "invalid_request_error", "`%s` is not supported for this model." % k)
    tc = body.get("tool_choice")
    if isinstance(tc, dict) and tc.get("type") in ("any", "tool"):
        return flags, (400, "invalid_request_error", 'tool_choice: type "tool" and "any" are not supported for this model.')
    eff = (body.get("output_config") or {}).get("effort")
    if eff is not None and eff not in ("low", "medium", "high", "xhigh", "max"):
        return flags, (400, "invalid_request_error", "output_config.effort: invalid value %r" % eff)
    for i, t in enumerate(body.get("tools") or []):
        if not isinstance(t, dict) or not t.get("name") or not isinstance(t.get("input_schema"), dict):
            return flags, (400, "invalid_request_error", "tools.%d: name and input_schema are required" % i)
        for k in t:
            if k not in KNOWN_TOOL:
                flags.append("tool key %s" % k)
    if msgs[-1].get("role") != "user":
        return flags, (400, "invalid_request_error", "This model does not support assistant message prefill. The conversation must end with a user message.")
    for i, m in enumerate(msgs):
        if m.get("role") not in ("user", "assistant"):
            return flags, (400, "invalid_request_error", "messages.%d.role: Input should be 'user' or 'assistant'" % i)
        for j, b in enumerate(blocks_of(m.get("content"))):
            t = b.get("type")
            if t == "text" and not str(b.get("text", "")).strip():
                return flags, (400, "invalid_request_error", "messages.%d.content.%d.text: text content blocks must be non-empty" % (i, j))
            if t == "thinking":
                if b.get("signature") != signature_of(prefix_hash(body, i)):
                    return flags, (400, "invalid_request_error", "messages.%d.content.%d: Invalid `signature` in `thinking` block. The block is bound to a different conversation. "
                                                                  "Remove the block, or set `thinking.block_binding.prefix_mismatch_behavior` to \"drop_block\"." % (i, j))
        if m.get("role") == "assistant":
            uses = [b.get("id") for b in blocks_of(m.get("content")) if b.get("type") == "tool_use"]
            if uses:
                nxt = blocks_of(msgs[i + 1].get("content")) if i + 1 < len(msgs) and msgs[i + 1].get("role") == "user" else []
                have = {b.get("tool_use_id") for b in nxt if b.get("type") == "tool_result"}
                if not set(uses) <= have:
                    return flags, (400, "invalid_request_error", "messages.%d: `tool_use` ids were found without `tool_result` blocks immediately after: %s" % (i, ", ".join(sorted(set(uses) - have))))
    return flags, None


# ------------------------------------------------------------------------------------------------ the answer

def to_openai(body):
    """The request as the OpenAI-shaped messages openai_mock.policy reads."""
    out = []
    if body.get("system"):
        out.append({"role": "system", "content": system_text(body)})
    for m in body.get("messages") or []:
        bl = blocks_of(m.get("content"))
        if m.get("role") == "user":
            for b in bl:
                if b.get("type") == "tool_result":
                    c = b.get("content")
                    out.append({"role": "tool", "tool_call_id": b.get("tool_use_id"), "content": c if isinstance(c, str) else "\n".join(x.get("text", "") for x in blocks_of(c))})
            texts = [b.get("text", "") for b in bl if b.get("type") == "text"]
            if texts:
                out.append({"role": "user", "content": "\n".join(texts)})
        else:
            calls = [{"id": b.get("id"), "type": "function", "function": {"name": b.get("name"), "arguments": json.dumps(b.get("input") or {})}} for b in bl if b.get("type") == "tool_use"]
            msg = {"role": "assistant", "content": "\n".join(b.get("text", "") for b in bl if b.get("type") == "text") or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out


def last_user_text(body):
    for m in reversed(body.get("messages") or []):
        if m.get("role") == "user":
            return "\n".join(b.get("text", "") for b in blocks_of(m.get("content")) if b.get("type") == "text")
    return ""


def answer(body):
    """-> (blocks, stop_reason, stop_details)."""
    sig = {"type": "thinking", "thinking": "", "signature": signature_of(prefix_hash(body, len(body.get("messages") or [])))}
    words = last_user_text(body)
    if "[[refuse]]" in words:
        return [], "refusal", {"type": "refusal", "category": "cyber", "explanation": "stand-in refusal for the dry run"}
    tools = [{"function": {"name": t.get("name")}} for t in body.get("tools") or []]
    kind, payload = om.policy(to_openai(body), tools)
    if "[[long]]" in words:
        return [sig, {"type": "text", "text": "a long answer that does not fit"}], "max_tokens", None
    if kind == "tool":
        blocks = [sig] + [{"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:20], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"])} for c in payload]
        return blocks, "tool_use", None
    return [sig, {"type": "text", "text": payload}], "end_turn", None


def usage_for(body, blocks):
    inp, creation, read, markers = simulate_cache(body)
    out = sum(tokens_of(b.get("text") or json.dumps(b.get("input") or {})) for b in blocks if b.get("type") != "thinking") + 40   # 40: the made-up thinking
    return {"input_tokens": inp, "cache_creation_input_tokens": creation, "cache_read_input_tokens": read, "output_tokens": out,
            "cache_creation": {"ephemeral_5m_input_tokens": creation, "ephemeral_1h_input_tokens": 0}}, markers


def message_of(blocks, stop_reason, stop_details, usage):
    msg = {"id": "msg_" + uuid.uuid4().hex[:20], "type": "message", "role": "assistant", "model": MODEL, "content": blocks, "stop_reason": stop_reason, "stop_sequence": None, "usage": usage}
    if stop_details:
        msg["stop_details"] = stop_details
    return msg


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._json(200, {"data": [{"id": MODEL, "type": "model", "display_name": "Claude Opus 5.5 (stand-in)"}], "has_more": False})

    def _error(self, status, etype, message):
        self._json(status, {"type": "error", "error": {"type": etype, "message": message}})

    def do_POST(self):
        parts = urlsplit(self.path)
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        seen = {"path": parts.path, "query": parts.query, "anthropic-beta": headers.get("anthropic-beta"), "anthropic-version": headers.get("anthropic-version"),
                "auth": "x-api-key" if headers.get("x-api-key") else ("bearer" if headers.get("authorization") else "none"), "user-agent": (headers.get("user-agent") or "")[:60]}
        if parts.path.rstrip("/") != "/v1/messages":
            write(LOG, {**seen, "status": 404})
            return self._error(404, "not_found_error", "no such path: %s" % parts.path)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            write(LOG, {**seen, "status": 400, "error": "bad json"})
            return self._error(400, "invalid_request_error", "the body is not valid JSON")
        flags, err = check(body, headers)
        beta = headers.get("anthropic-beta") or ""
        if "server-side-fallback" in beta:
            flags.append("server-side-fallback beta")
        info = {**seen, "flags": flags, "stream": bool(body.get("stream")), "model": body.get("model"), "max_tokens": body.get("max_tokens"), "keys": sorted(body),
                "thinking": body.get("thinking"), "output_config": body.get("output_config"), "tool_choice": body.get("tool_choice"), "n_tools": len(body.get("tools") or []),
                "tool_keys": sorted({k for t in body.get("tools") or [] if isinstance(t, dict) for k in t}), "n_messages": len(body.get("messages") or []),
                "thinking_blocks_in": sum(1 for m in body.get("messages") or [] for b in blocks_of(m.get("content")) if b.get("type") == "thinking"),
                "temperature": body.get("temperature"), "metadata": body.get("metadata")}
        write(BODIES, {"body": body})
        if err:
            write(LOG, {**info, "status": err[0], "error": err[2][:300]})
            return self._error(*err)
        blocks, stop, details = answer(body)
        usage, markers = usage_for(body, blocks)
        write(LOG, {**info, "status": 200, "cache_markers": markers, "usage": usage, "stop_reason": stop, "out": [b.get("type") for b in blocks]})
        msg = message_of(blocks, stop, details, usage)
        if not body.get("stream"):
            return self._json(200, msg)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("connection", "close")
        self.end_headers()

        def ev(name, data):
            self.wfile.write(("event: %s\ndata: %s\n\n" % (name, json.dumps(data))).encode())
            self.wfile.flush()

        ev("message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None, "stop_details": None, "usage": {**usage, "output_tokens": 1}}})
        for i, b in enumerate(blocks):
            if b["type"] == "thinking":
                ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
                ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "signature_delta", "signature": b["signature"]}})
            elif b["type"] == "text":
                ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
                for k in range(0, len(b["text"]), 24):
                    ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"][k:k + 24]}})
            else:
                ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}})
                js = json.dumps(b["input"])
                cut = max(1, len(js) // 2)
                for piece in (js[:cut], js[cut:]):
                    ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": piece}})
            ev("content_block_stop", {"type": "content_block_stop", "index": i})
        delta = {"stop_reason": stop, "stop_sequence": None}
        if details:
            delta["stop_details"] = details
        ev("message_delta", {"type": "message_delta", "delta": delta, "usage": usage})
        ev("message_stop", {"type": "message_stop"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
