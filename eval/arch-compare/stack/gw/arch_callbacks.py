"""The scratch gateway's callbacks for the architecture comparison (eval/arch-compare/README.md), next to the tag's tai_callbacks.py, which stays as it was.

What the comparison needs of the gateway's log, and the tag's callbacks do not give:
  - the ALIAS the client asked for, and the ROLE it implies: the conversation asks for `h`, `q` or `b`, the host's two record writers for `h-writer`, `q-writer` or `b-writer`
    (the same model behind both aliases, see config.yaml), so a turn's cost is the session's and the writers' apart (design 3.4, 7.2);
  - the ANATOMY of every request (bytes of the system prompt, the tool definitions and the messages, the number and names of the tools): the check that an architecture
    sends the tools it should (V3), and the request's composition (design 7.2);
  - a CALL ID joining a request to its result;
  - for the two hosted models (z.ai's GLM-5.3-Flash `h` and GLM-5.4 `b`, whose thinking cannot be switched off) the usage in full: `in` = every input token (the cached ones included),
    `cached` = the part read from the cache, `out` = output tokens INCLUDING the thinking that is never returned, `reasoning` = the thinking tokens when the provider says how many it
    spent (`completion_tokens_details.reasoning_tokens`), the finish reason and the provider's own usage object (`raw_usage`).
One JSON line per event in GATEWAY_LOG (the same file and the same `ok` / `fail` events tai_callbacks writes: its readers still work): `request`, `ok`, `fail`.
With ARCH_CAPTURE_DIR set (the pilot only) the whole request body is also written to <dir>/<call id>.json, to look at it and to try it on the local server.

What this file does for the hosted models (aliases h, h-writer, b, b-writer and the pilot's bmax, bmax-writer; 2026-12-03), each change written in the request's event as `changes`:
  - the writers' max_tokens (900 in the host's code) is raised to ARCH_WRITER_MAX_TOKENS (8000): z.ai counts the thinking in the cap and the thinking cannot be switched off, so 900 could
    end in the middle of the thinking and the writer would have nothing to read; the value asked for and the value sent are both in the event;
  - the reasoning a client sends back is KEPT (ARCH_REPLAY_THINKING=keep, the default): z.ai's documentation (thinking-mode) says that with tools "thinking blocks should be explicitly
    preserved and returned together with the tool results" and that on GLM-5.4 preserved thinking is on by default and the complete, unmodified reasoning_content must come back or "performance
    may degrade and cache hit rates may be affected". The tag's own rule (strip what a client replays: written for DeepSeek and Cerebras, which reject or ignore it) would handicap exactly
    the architectures that loop on tools (A2, A3), not A1: ARCH_REPLAY_THINKING=strip applies it again (the fallback if z.ai answers HTTP 400 to a replay). The request's event says which
    mode it was and how many of its assistant messages carried reasoning (`replay`). The same mode for h and b.
The thinking settings themselves (type enabled, clear_thinking, reasoning_effort) are in config.yaml (`extra_body`), not here; the `ok` and `fail` events carry what LiteLLM sent. The local
model's alias (and the stand-in's) still gets the tag's strip rule, as on the live gateway.
"""
import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # the proxy loads this file by path: its sibling tai_callbacks.py is not on sys.path otherwise
import tai_callbacks as base  # noqa: E402

LOG = base.LOG
CAPTURE = os.environ.get("ARCH_CAPTURE_DIR", "")
HOSTED_ALIASES = ("h", "h-writer", "b", "b-writer", "bmax", "bmax-writer")
WRITER_MAX_TOKENS = int(os.environ.get("ARCH_WRITER_MAX_TOKENS", "8000") or 8000)
REPLAY = os.environ.get("ARCH_REPLAY_THINKING", "keep")            # keep (default) | strip: see the docstring


def role_of(alias):
    alias = str(alias or "")
    if alias.endswith("-writer"):
        return "writer"
    return "session" if alias else "other"


def is_hosted(alias):
    return str(alias or "") in HOSTED_ALIASES


def _bytes(obj):
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))


def _tool_name(tool):
    if not isinstance(tool, dict):
        return ""
    return (tool.get("function") or {}).get("name") or tool.get("name") or ""


def anatomy(data):
    """The size of what a request carries, by part (design 7.2). The system prompt is a message of the chat-completions format."""
    msgs = [m for m in (data.get("messages") or []) if isinstance(m, dict)]
    system = [m for m in msgs if m.get("role") in ("system", "developer")]
    rest = [m for m in msgs if m.get("role") not in ("system", "developer")]
    tools = [t for t in (data.get("tools") or []) if isinstance(t, dict)]
    return {"system_bytes": _bytes(system), "tools_bytes": _bytes(tools), "messages_bytes": _bytes(rest), "n_messages": len(msgs),
            "n_tools": len(tools), "tool_names": [_tool_name(t) for t in tools], "stream": bool(data.get("stream"))}


def _get(obj, name):
    if obj is None:
        return None
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def usage_detail(response_obj, hosted=False):
    """{in, out, cached[, reasoning, raw_usage, finish_reason]} from whatever shape the response has.
    For the local model this is tai_callbacks._usage unchanged. For the hosted models the same three numbers plus the thinking tokens, the finish reason and the provider's usage object
    (the chat-completions shape: prompt_tokens already counts the cached ones)."""
    out = dict(base._usage(response_obj))
    if not hosted:
        return out
    usage = _get(response_obj, "usage")
    if usage is None:
        return out
    reasoning = _int(_get(_get(usage, "completion_tokens_details"), "reasoning_tokens"))
    if reasoning is not None:
        out["reasoning"] = reasoning
    try:
        raw = usage if isinstance(usage, dict) else (usage.model_dump() if hasattr(usage, "model_dump") else vars(usage))
        out["raw_usage"] = json.dumps(raw, default=str)[:700]
    except Exception:
        pass
    choices = _get(response_obj, "choices")
    finish = _get(choices[0], "finish_reason") if isinstance(choices, list) and choices else None
    if finish is not None:
        out["finish_reason"] = finish
    # the reasoning TEXT the answer carried (characters): on z.ai's Coding Plan endpoint usage.completion_tokens_details.reasoning_tokens is not a count of thinking (probe of 2026-12-03:
    # 2 of 3 output tokens with thinking disabled, 32 of 33 after a tool result at effort low, none of it with any reasoning text), so the text itself is measured as well
    message = _get(choices[0], "message") if isinstance(choices, list) and choices else None
    reasoning_text = _get(message, "reasoning_content")
    out["reasoning_chars"] = len(reasoning_text) if isinstance(reasoning_text, str) else 0
    return out


def replay_counts(messages):
    """{assistant: how many assistant messages the request carries, with_reasoning: how many of them carry reasoning (a reasoning field of the chat format or a thinking block)}."""
    n = r = 0
    for msg in messages or []:
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        n += 1
        content = msg.get("content")
        blocks = isinstance(content, list) and any(isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking") for b in content)
        if blocks or any(msg.get(f) for f in base.REPLAYED_REASONING_FIELDS):
            r += 1
    return {"assistant": n, "with_reasoning": r}


class ArchHandler(base.TaiHandler):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        alias = data.get("model")
        replay = None
        if is_hosted(alias):
            replay = dict(replay_counts(data.get("messages")), mode="keep" if REPLAY == "keep" else "strip")
        if replay is None or replay["mode"] == "strip":
            data = await super().async_pre_call_hook(user_api_key_dict, cache, data, call_type)   # strips replayed reasoning, as the tag's does
        changes = {}
        if is_hosted(alias) and role_of(alias) == "writer":
            try:
                for key in ("max_tokens", "max_completion_tokens"):
                    cur = data.get(key)
                    if isinstance(cur, int) and cur < WRITER_MAX_TOKENS:
                        changes["max_tokens"] = [cur, WRITER_MAX_TOKENS]
                        data[key] = WRITER_MAX_TOKENS
            except Exception as exc:
                base._write({"event": "hook_error", "error": repr(exc)[:200]})
        try:
            call_id = uuid.uuid4().hex[:16]
            meta = data.get("metadata")
            if not isinstance(meta, dict):
                meta = {}
                data["metadata"] = meta
            meta["arch_alias"] = alias
            meta["arch_call_id"] = call_id
            event = {"event": "request", "alias": alias, "role": role_of(alias), "call_id": call_id, "call_type": str(call_type), **anatomy(data)}
            if changes:
                event["changes"] = changes
            if replay is not None:
                event["replay"] = replay
            for key in ("tool_choice", "thinking", "reasoning_effort"):
                if data.get(key) is not None:
                    event[key] = data.get(key)
            for key in ("max_tokens", "max_completion_tokens"):
                if isinstance(data.get(key), int):
                    event[key] = data.get(key)
            base._write(event)
            if CAPTURE:
                os.makedirs(CAPTURE, exist_ok=True)
                with open(os.path.join(CAPTURE, "%d-%s.json" % (int(time.time()), call_id)), "w", encoding="utf-8") as f:
                    json.dump({k: v for k, v in data.items() if k not in ("metadata",)}, f, ensure_ascii=False, default=str)
        except Exception as exc:
            base._write({"event": "hook_error", "error": repr(exc)[:200]})
        return data

    @staticmethod
    def _meta(kwargs):
        meta = (kwargs.get("litellm_params") or {}).get("metadata") or kwargs.get("metadata") or {}
        return meta if isinstance(meta, dict) else {}

    @staticmethod
    def _sent(kwargs):
        """What LiteLLM added to the client's request for this deployment: the thinking settings of config.yaml's `extra_body` (they are added after the request event is written)."""
        try:
            eb = (kwargs.get("optional_params") or {}).get("extra_body")
            return {"extra_body": eb} if isinstance(eb, dict) and eb else {}
        except Exception:
            return {}

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = self._meta(kwargs)
            alias = meta.get("arch_alias") or meta.get("model_group")
            obj = kwargs.get("complete_streaming_response") or response_obj
            base._write({"event": "ok", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": 200, **usage_detail(obj, is_hosted(alias)), **self._sent(kwargs)})
        except Exception as exc:
            base._write({"event": "hook_error", "error": "log_success: " + repr(exc)[:200]})

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = self._meta(kwargs)
            alias = meta.get("arch_alias") or meta.get("model_group")
            exc = kwargs.get("exception")
            base._write({"event": "fail", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": getattr(exc, "status_code", None), "error": str(exc)[:240], **self._sent(kwargs)})
        except Exception:
            pass


handler = ArchHandler()
