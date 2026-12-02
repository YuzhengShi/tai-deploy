#!/usr/bin/env python3
"""A dated, verbatim record of what z.ai's pay-as-you-go chat endpoint answers to the requests the experiment depends on, written to a markdown file (results/zai-api-observations-<date>.md).

  python3 zai_observe.py [--out FILE]

For every request: the UTC time, the URL, the headers with the key MASKED, the request body exactly as sent, the HTTP status, the response's Date header and its body exactly as received. The
requests (each a tiny one: nothing here is billed; an account without a balance answers 429/1113 to a valid one):
  - thinking disabled on glm-5.3-flash and glm-5.4      -> HTTP 400, code 1210 (the models always think)
  - reasoning_effort "bogus"                            -> HTTP 400, code 1210 (low, high or max only)
  - thinking enabled, effort low, clear_thinking false  -> a valid request: reaches the balance check (429/1113 while the account has none), on both models
  - effort max                                          -> valid
  - clear_thinking "bogus"                              -> HTTP 400 (the field is a boolean z.ai parses)
  - an assistant message that carries reasoning_content -> valid (the replay of reasoning is accepted structurally)
The key is read from ~/tai-arch/keys.env (ZAI_API_KEY, ZAI_API_BASE) and never printed or written. Run it again after a top-up to see the same requests answered.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

keys = {}
with open(os.path.expanduser("~/tai-arch/keys.env"), encoding="utf-8") as _f:
    for _line in _f:
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            keys[_k.strip()] = _v.strip().strip('"').strip("'")
BASE = keys["ZAI_API_BASE"].rstrip("/")
KEY = keys["ZAI_API_KEY"]
URL = BASE + "/chat/completions"
Q1 = [{"role": "user", "content": "Reply with exactly: ok"}]
THINK = {"type": "enabled", "clear_thinking": False}


def req(label, body):
    data = json.dumps(body, ensure_ascii=False).encode()
    r = urllib.request.Request(URL, data=data, method="POST", headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            status, text, date = resp.status, resp.read().decode("utf-8", "replace"), resp.headers.get("Date")
    except urllib.error.HTTPError as e:
        status, text, date = e.code, e.read().decode("utf-8", "replace"), e.headers.get("Date")
    return {"label": label, "utc": when, "request": data.decode(), "status": status, "date": date, "response": text}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    cases = [
        ("glm-5.3-flash, thinking disabled", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": 600, "thinking": {"type": "disabled"}}),
        ("glm-5.4, thinking disabled", {"model": "glm-5.4", "messages": Q1, "max_tokens": 600, "thinking": {"type": "disabled"}}),
        ("glm-5.3-flash, reasoning_effort bogus", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": 600, "thinking": {"type": "enabled"}, "reasoning_effort": "bogus"}),
        ("glm-5.3-flash, thinking enabled, clear_thinking false, effort low", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": 600, "thinking": THINK, "reasoning_effort": "low"}),
        ("glm-5.4, thinking enabled, clear_thinking false, effort low", {"model": "glm-5.4", "messages": Q1, "max_tokens": 600, "thinking": THINK, "reasoning_effort": "low"}),
        ("glm-5.4, effort max", {"model": "glm-5.4", "messages": Q1, "max_tokens": 600, "thinking": THINK, "reasoning_effort": "max"}),
        ("glm-5.3-flash, clear_thinking bogus", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": "bogus"}, "reasoning_effort": "low"}),
        ("glm-5.4, an assistant message that carries reasoning_content", {"model": "glm-5.4", "max_tokens": 600, "thinking": THINK, "reasoning_effort": "low",
         "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello", "reasoning_content": "The user greets me."}, {"role": "user", "content": "again"}]}),
    ]
    rows = [req(label, body) for label, body in cases]
    day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "zai-api-observations-%s.md" % day.replace("-", ""))
    lines = ["# What z.ai's pay-as-you-go endpoint answered (%s)" % day, "",
             "Written by `stack/zai_observe.py`. Endpoint `POST %s`. Headers sent: `Authorization: Bearer ****` (the key is masked, never written), `Content-Type: application/json`." % URL, "",
             "| request | HTTP | code and message |", "|---|---|---|"]
    for r in rows:
        try:
            err = json.loads(r["response"]).get("error")
            note = "%s %s" % (err.get("code"), err.get("message")) if isinstance(err, dict) else r["response"][:120]
        except ValueError:
            note = r["response"][:120]
        lines.append("| %s | %s | %s |" % (r["label"], r["status"], str(note).replace("|", "/")[:200]))
    lines += ["", "## Verbatim", ""]
    for r in rows:
        lines += ["### %s" % r["label"], "", "- UTC time of the request: %s; response Date header: %s" % (r["utc"], r["date"]), "- request body as sent:", "", "```json", r["request"], "```", "",
                  "- HTTP status: %s; response body as received:" % r["status"], "", "```json", r["response"], "```", ""]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("written:", os.path.abspath(out))
    for r in rows:
        print("%-72s HTTP %s" % (r["label"], r["status"]))


if __name__ == "__main__":
    main()
