"""The scratch gateway's callbacks for the architecture comparison (eval/arch-compare/README.md), next to the tag's tai_callbacks.py, which stays as it was.

What the comparison needs of the gateway's log, and the tag's callbacks do not give:
  - the ALIAS the client asked for, and the ROLE it implies: the conversation asks for `h` or `q`, the host's two record writers for `h-writer` or `q-writer`
    (the same model behind both aliases, see config.yaml), so a turn's cost is the session's and the writers' apart (design 3.4, 7.2);
  - the ANATOMY of every request (bytes of the system prompt, the tool definitions and the messages, the number and names of the tools): the check that an architecture
    sends the tools it should (V3), and the request's composition (design 7.2);
  - a CALL ID joining a request to its result.
One JSON line per event in GATEWAY_LOG (the same file and the same `ok` / `fail` events tai_callbacks writes: its readers still work): `request`, `ok`, `fail`.
With ARCH_CAPTURE_DIR set (the pilot only) the whole request body is also written to <dir>/<call id>.json, to look at it and to try it on the local server.
"""
import json
import os
import time
import uuid

import tai_callbacks as base

LOG = base.LOG
CAPTURE = os.environ.get("ARCH_CAPTURE_DIR", "")


def role_of(alias):
    alias = str(alias or "")
    if alias.endswith("-writer"):
        return "writer"
    return "session" if alias else "other"


def _bytes(obj):
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))


def _tool_name(tool):
    if not isinstance(tool, dict):
        return ""
    return (tool.get("function") or {}).get("name") or tool.get("name") or ""


def anatomy(data):
    """The size of what a request carries, by part (design 7.2)."""
    msgs = [m for m in (data.get("messages") or []) if isinstance(m, dict)]
    system = [m for m in msgs if m.get("role") in ("system", "developer")]
    rest = [m for m in msgs if m.get("role") not in ("system", "developer")]
    tools = [t for t in (data.get("tools") or []) if isinstance(t, dict)]
    return {"system_bytes": _bytes(system), "tools_bytes": _bytes(tools), "messages_bytes": _bytes(rest), "n_messages": len(msgs),
            "n_tools": len(tools), "tool_names": [_tool_name(t) for t in tools], "stream": bool(data.get("stream"))}


class ArchHandler(base.TaiHandler):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        data = await super().async_pre_call_hook(user_api_key_dict, cache, data, call_type)   # strips replayed reasoning, as the tag's does
        try:
            alias = data.get("model")
            call_id = uuid.uuid4().hex[:16]
            meta = data.get("metadata")
            if not isinstance(meta, dict):
                meta = {}
                data["metadata"] = meta
            meta["arch_alias"] = alias
            meta["arch_call_id"] = call_id
            base._write({"event": "request", "alias": alias, "role": role_of(alias), "call_id": call_id, **anatomy(data)})
            if CAPTURE:
                os.makedirs(CAPTURE, exist_ok=True)
                with open(os.path.join(CAPTURE, "%d-%s.json" % (int(time.time()), call_id)), "w", encoding="utf-8") as f:
                    json.dump({k: v for k, v in data.items() if k not in ("metadata",)}, f, ensure_ascii=False, default=str)
        except Exception as exc:
            base._write({"event": "hook_error", "error": repr(exc)[:200]})
        return data

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = (kwargs.get("litellm_params") or {}).get("metadata") or {}
            alias = meta.get("arch_alias") or meta.get("model_group")
            base._write({"event": "ok", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": 200, **base._usage(response_obj)})
        except Exception:
            pass

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        try:
            meta = (kwargs.get("litellm_params") or {}).get("metadata") or {}
            alias = meta.get("arch_alias") or meta.get("model_group")
            exc = kwargs.get("exception")
            base._write({"event": "fail", "alias": alias, "role": role_of(alias), "call_id": meta.get("arch_call_id"), "model": kwargs.get("model"),
                         "seconds": round((end_time - start_time).total_seconds(), 2), "status": getattr(exc, "status_code", None), "error": str(exc)[:240]})
        except Exception:
            pass


handler = ArchHandler()
