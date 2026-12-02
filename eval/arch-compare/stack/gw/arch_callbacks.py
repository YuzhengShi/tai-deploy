"""The scratch gateway's callbacks for the architecture comparison (eval/arch-compare/README.md), next to the tag's tai_callbacks.py, which stays as it was.

What the comparison needs of the gateway's log, and the tag's callbacks do not give:
  - the ALIAS the client asked for, and the ROLE it implies: the conversation asks for `h`, `q` or `b`, the host's two record writers for `h-writer`, `q-writer` or `b-writer`
    (the same model behind both aliases, see config.yaml), so a turn's cost is the session's and the writers' apart (design 3.4, 7.2);
  - the ANATOMY of every request (bytes of the system prompt, the tool definitions and the messages, the number and names of the tools): the check that an architecture
    sends the tools it should (V3), and the request's composition (design 7.2);
  - a CALL ID joining a request to its result;
  - for model B the usage in Anthropic's terms: `in` = every input token (uncached + cache read + cache write), `cached` = the cache read, `cache_write` = the cache write, `out` = output
    tokens INCLUDING the thinking that is never returned, and the stop reason (`refusal` and `max_tokens` are results of the model, design 9.4).
One JSON line per event in GATEWAY_LOG (the same file and the same `ok` / `fail` events tai_callbacks writes: its readers still work): `request`, `ok`, `fail`.
With ARCH_CAPTURE_DIR set (the pilot only) the whole request body is also written to <dir>/<call id>.json, to look at it and to try it on the local server.

What this file does for model B only (aliases b, b-writer and the dry-run pair b-dry, b-dry-writer; design 11.1), each change written in the request's event as `changes`:
  - the sampling parameters temperature, top_p and top_k are REMOVED: Claude Opus 5.5 answers HTTP 400 to any of them, and the host's two record writers send temperature 0.1;
  - the writers' max_tokens (900 in the host's code) is raised to ARCH_B_WRITER_MAX_TOKENS (8000): the cap holds the thinking AND the reply on this model, so 900 would end in the middle of the
    thinking and the writer would have nothing to read; the value asked for and the value sent are both in the event;
  - the tag's rule that strips the thinking blocks a client replays is NOT applied (ARCH_B_THINKING=keep, the default): they go back to Anthropic as they came, which is what its documentation asks
    for in a tool loop and what pi's own Anthropic client does. ARCH_B_THINKING=strip applies the tag's rule (all blocks removed, which the API allows), the fallback if the real API refuses the replay.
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
B_ALIASES = ("b", "b-writer", "b-dry", "b-dry-writer")
SAMPLING = ("temperature", "top_p", "top_k")
B_WRITER_MAX_TOKENS = int(os.environ.get("ARCH_B_WRITER_MAX_TOKENS", "8000") or 8000)
B_THINKING = os.environ.get("ARCH_B_THINKING", "keep")
B_EFFORT = os.environ.get("ARCH_B_EFFORT", "medium")      # design D15: written into every request as output_config.effort (LiteLLM's extra_body does not reach the provider)


def role_of(alias):
    alias = str(alias or "")
    if alias.endswith("-writer"):
        return "writer"
    return "session" if alias else "other"


def is_b(alias):
    return str(alias or "") in B_ALIASES


def _bytes(obj):
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))


def _tool_name(tool):
    if not isinstance(tool, dict):
        return ""
    return (tool.get("function") or {}).get("name") or tool.get("name") or ""


def anatomy(data):
    """The size of what a request carries, by part (design 7.2). The system prompt is a message of the chat-completions format and the top-level `system` of Anthropic's."""
    msgs = [m for m in (data.get("messages") or []) if isinstance(m, dict)]
    system = [m for m in msgs if m.get("role") in ("system", "developer")]
    rest = [m for m in msgs if m.get("role") not in ("system", "developer")]
    tools = [t for t in (data.get("tools") or []) if isinstance(t, dict)]
    top = data.get("system")
    return {"system_bytes": _bytes(system) + (_bytes(top) if top else 0), "tools_bytes": _bytes(tools), "messages_bytes": _bytes(rest), "n_messages": len(msgs),
            "n_tools": len(tools), "tool_names": [_tool_name(t) for t in tools], "stream": bool(data.get("stream"))}


def _get(obj, name):
    if obj is None:
        return None
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def usage_detail(response_obj, b=False):
    """{in, out, cached[, cache_write, raw_usage, stop_reason, finish_reason]} from whatever shape the response has.
    For the tag's models this is tai_callbacks._usage unchanged. For B: Anthropic's own response (`input_tokens` WITHOUT the cache parts) and LiteLLM's chat-completions one (`prompt_tokens`
    WITH them) are both brought to the same terms: in = uncached + cache read + cache write."""
    out = dict(base._usage(response_obj))
    if not b:
        return out
    usage = _get(response_obj, "usage")
    if usage is None:
        return out
    details = _get(usage, "prompt_tokens_details")
    read = _int(_get(usage, "cache_read_input_tokens"))
    if read is None:
        read = _int(_get(details, "cached_tokens"))
    write = _int(_get(usage, "cache_creation_input_tokens"))
    if write is None:
        write = _int(_get(details, "cache_creation_tokens"))
    if _int(_get(usage, "prompt_tokens")) is not None:           # LiteLLM's chat-completions Usage: prompt_tokens already counts the cache parts
        total = _int(_get(usage, "prompt_tokens"))
        shape = "chat"
    else:                                                          # Anthropic's: input_tokens is only what was not cached
        total = (_int(_get(usage, "input_tokens")) or 0) + (read or 0) + (write or 0)
        shape = "anthropic"
    out.update({"in": total, "cached": read or 0, "cache_write": write or 0, "usage_shape": shape})
    out["out"] = _int(_get(usage, "completion_tokens")) if _int(_get(usage, "completion_tokens")) is not None else _int(_get(usage, "output_tokens"))
    try:
        raw = usage if isinstance(usage, dict) else (usage.model_dump() if hasattr(usage, "model_dump") else vars(usage))
        out["raw_usage"] = json.dumps(raw, default=str)[:700]
    except Exception:
        pass
    stop = _get(response_obj, "stop_reason")
    choices = _get(response_obj, "choices")
    finish = _get(choices[0], "finish_reason") if isinstance(choices, list) and choices else None
    if stop is not None:
        out["stop_reason"] = stop
    if finish is not None:
        out["finish_reason"] = finish
    return out


class ArchHandler(base.TaiHandler):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        alias = data.get("model")
        changes = {}
        if is_b(alias):
            try:
                for k in SAMPLING:
                    if k in data:
                        changes.setdefault("removed", []).append(k)
                        del data[k]
                if B_EFFORT:                                   # the effort is configuration, not the API's default: written here for both routes
                    cfg = data.get("output_config") if isinstance(data.get("output_config"), dict) else {}
                    if cfg.get("effort") != B_EFFORT:
                        changes["effort"] = B_EFFORT
                    data["output_config"] = dict(cfg, effort=B_EFFORT)
                if role_of(alias) == "writer":
                    for key in ("max_tokens", "max_completion_tokens"):
                        cur = data.get(key)
                        if isinstance(cur, int) and cur < B_WRITER_MAX_TOKENS:
                            changes["max_tokens"] = [cur, B_WRITER_MAX_TOKENS]
                            data[key] = B_WRITER_MAX_TOKENS
                if B_THINKING == "strip":
                    n = base.strip_replayed_reasoning(data.get("messages"))
                    if n:
                        base._write({"event": "stripped_thinking", "blocks": n})
                        changes["stripped_thinking"] = n
            except Exception as exc:
                base._write({"event": "hook_error", "error": repr(exc)[:200]})
        else:
            data = await super().async_pre_call_hook(user_api_key_dict, cache, data, call_type)   # strips replayed reasoning, as the tag's does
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
            for key in ("tool_choice", "thinking", "output_config"):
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

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = self._meta(kwargs)
            alias = meta.get("arch_alias") or meta.get("model_group")
            obj = kwargs.get("complete_streaming_response") or response_obj
            base._write({"event": "ok", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": 200, **usage_detail(obj, is_b(alias))})
        except Exception as exc:
            base._write({"event": "hook_error", "error": "log_success: " + repr(exc)[:200]})

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = self._meta(kwargs)
            alias = meta.get("arch_alias") or meta.get("model_group")
            exc = kwargs.get("exception")
            base._write({"event": "fail", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": getattr(exc, "status_code", None), "error": str(exc)[:240]})
        except Exception:
            pass


handler = ArchHandler()
