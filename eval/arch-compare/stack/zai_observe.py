#!/usr/bin/env python3
"""A dated, verbatim record of what z.ai's chat endpoint answers to the requests the experiment depends on, written to a markdown file in results/ (never over an earlier one).

  python3 zai_observe.py [--base URL] [--out FILE]

The endpoint is the GLM Coding Plan's (https://api.z.ai/api/coding/paas/v4, the owner's decision of 2026-12-03, the same one the live gateway's `glm` alias uses) unless --base names another
one (the standard pay-as-you-go endpoint https://api.z.ai/api/paas/v4: the record of 2026-12-03 in results/zai-api-observations-20261203.md was made there). The file is named
zai-api-observations-coding-<local date>.md (standard endpoint: zai-api-observations-<date>.md); when that name exists, -2, -3 ... is added. Nothing is overwritten.

For every request: the UTC time, the URL, the request body exactly as sent (a long prefix is shown by its first and last line and its sha256), the HTTP status, the seconds it took, the response
headers that matter (date, content type, retry-after, rate-limit and quota headers; nothing else) and the body exactly as received. The requests (each tiny; at most 14, one at a time, because
this endpoint holds back requests sent together, and its quota is the live service's too):
  - thinking disabled on glm-5.3-flash and glm-5.4       -> does the endpoint accept it, and does the answer still think (reasoning_content, reasoning tokens)?
  - reasoning_effort "bogus"                             -> a 400 shows that the field is parsed
  - thinking enabled, effort low, clear_thinking false   -> the experiment's own setting, on both models; effort max on glm-5.4
  - clear_thinking "bogus"                               -> a 400 shows that the field is parsed
  - an assistant message that carries reasoning_content  -> the replay of reasoning is accepted
  - the same 3k-token prefix twice on each model         -> does the usage report cached tokens (prompt_tokens_details.cached_tokens) on the second?
  - a streamed request on each model (stream_options include_usage) -> what the stream's last chunks hold: usage, reasoning tokens
If two refusals (HTTP 401, 403 or 429) come in a row, it stops and the rest is recorded as not sent: the answers so far are what there is to sort (nothing is retried).
The key is read from ~/tai-arch/keys.env (ZAI_API_KEY only; the endpoint is not read from there) and is never printed or written.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

CODING = "https://api.z.ai/api/coding/paas/v4"
STANDARD = "https://api.z.ai/api/paas/v4"
CAP = 2000                                   # holds the thinking of a model that always thinks, and a one-word answer
Q1 = [{"role": "user", "content": "Reply with exactly: ok"}]
THINK = {"type": "enabled", "clear_thinking": False}
PREFIX = "\n".join("Note %d: worker %d handles shard %d and reports to node %d." % (n, n % 17, (n * 7) % 31, (n * 3) % 13) for n in range(1, 201))
PREFIX_SHA = hashlib.sha256(PREFIX.encode()).hexdigest()
KEEP_HEADER = re.compile(r"^(date|content-type|retry-after|x-request-id|request-id|x-ratelimit.*|ratelimit.*|x-.*(limit|quota|remaining|reset).*)$", re.I)
REFUSED = (401, 403, 429)


def read_key():
    with open(os.path.expanduser("~/tai-arch/keys.env"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("ZAI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no ZAI_API_KEY in ~/tai-arch/keys.env: run setup_keys.sh first")


def shown(body):
    """The request body as it goes in the record: the long prefix replaced by a marker (its sha256 is there, and the text is a fixed function of n in this file)."""
    text = json.dumps(body, ensure_ascii=False)
    return text.replace(json.dumps(PREFIX)[1:-1], "<%d lines 'Note n: worker ..' for n = 1..200, first 'Note 1: worker 1 handles shard 7 and reports to node 3.', sha256 %s>" % (PREFIX.count("\n") + 1, PREFIX_SHA))


def req(url, key, label, body, stream=False):
    data = json.dumps(body, ensure_ascii=False).encode()
    r = urllib.request.Request(url, data=data, method="POST", headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t = time.time()
    status, headers, text = None, {}, ""
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            status, headers = resp.status, dict(resp.headers.items())
            text = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status, headers, text = e.code, dict(e.headers.items()), e.read().decode("utf-8", "replace")
    except Exception as e:                                     # a dropped connection or a timeout: recorded as it was
        text = "no HTTP answer: %r" % (e,)
    seconds = round(time.time() - t, 1)
    if stream and status == 200:
        text = stream_summary(text)
    return {"label": label, "utc": when, "request": shown(body), "status": status, "seconds": seconds, "headers": {k: v for k, v in headers.items() if KEEP_HEADER.match(k)}, "response": text}


def stream_summary(text):
    """What a streamed answer held, without the whole stream: the number of chunks, how many carried reasoning_content, the first chunk and the last three, verbatim."""
    lines = [l for l in text.splitlines() if l.startswith("data:")]
    parsed = []
    for l in lines:
        try:
            parsed.append(json.loads(l[5:].strip()))
        except ValueError:
            parsed.append(None)
    with_reasoning = sum(1 for p in parsed if p and any((c.get("delta") or {}).get("reasoning_content") for c in p.get("choices") or []))
    with_content = sum(1 for p in parsed if p and any((c.get("delta") or {}).get("content") for c in p.get("choices") or []))
    usage = next((p.get("usage") for p in reversed(parsed) if p and p.get("usage")), None)
    return json.dumps({"stream": True, "data_lines": len(lines), "chunks_with_reasoning_content": with_reasoning, "chunks_with_content": with_content, "usage_in_stream": usage,
                       "first_data_line": lines[0] if lines else None, "last_three_data_lines": lines[-3:]}, ensure_ascii=False, indent=1)


def summarize(row):
    """One line for the table: the error code and message, or what a 200 answer held."""
    text = row["response"]
    try:
        j = json.loads(text)
    except ValueError:
        return text[:150]
    err = j.get("error") if isinstance(j, dict) else None
    if isinstance(err, dict):
        return "%s %s" % (err.get("code"), err.get("message"))
    if isinstance(j, dict) and j.get("stream"):
        u = j.get("usage_in_stream") or {}
        return "stream: %d data lines, %d with reasoning_content, %d with content; usage %s" % (j["data_lines"], j["chunks_with_reasoning_content"], j["chunks_with_content"], u or "none")
    if isinstance(j, dict) and j.get("choices"):
        ch = j["choices"][0]
        m = ch.get("message") or {}
        u = j.get("usage") or {}
        det, pdet = u.get("completion_tokens_details") or {}, u.get("prompt_tokens_details") or {}
        return "finish %s; content %r; reasoning_content %d chars; reasoning_tokens %s; in %s, cached %s, out %s" % (
            ch.get("finish_reason"), (m.get("content") or "")[:30], len(m.get("reasoning_content") or ""), det.get("reasoning_tokens", "-"), u.get("prompt_tokens"), pdet.get("cached_tokens", "-"), u.get("completion_tokens"))
    return text[:150]


def cases():
    cache = lambda model: [{"role": "user", "content": PREFIX + "\n\nReply with exactly: ok"}]
    return [
        ("glm-5.3-flash, thinking disabled", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": CAP, "thinking": {"type": "disabled"}}, False),
        ("glm-5.4, thinking disabled", {"model": "glm-5.4", "messages": Q1, "max_tokens": CAP, "thinking": {"type": "disabled"}}, False),
        ("glm-5.3-flash, reasoning_effort bogus", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": CAP, "thinking": {"type": "enabled"}, "reasoning_effort": "bogus"}, False),
        ("glm-5.3-flash, thinking enabled, clear_thinking false, effort low", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.4, thinking enabled, clear_thinking false, effort low", {"model": "glm-5.4", "messages": Q1, "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.4, effort max", {"model": "glm-5.4", "messages": Q1, "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "max"}, False),
        ("glm-5.3-flash, clear_thinking bogus", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": CAP, "thinking": {"type": "enabled", "clear_thinking": "bogus"}, "reasoning_effort": "low"}, False),
        ("glm-5.4, an assistant message that carries reasoning_content", {"model": "glm-5.4", "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low",
         "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello", "reasoning_content": "The user greets me."}, {"role": "user", "content": "again"}]}, False),
        ("glm-5.3-flash, 3k-token prefix, first time", {"model": "glm-5.3-flash", "messages": cache("f"), "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.3-flash, the same prefix again", {"model": "glm-5.3-flash", "messages": cache("f"), "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.4, 3k-token prefix, first time", {"model": "glm-5.4", "messages": cache("t"), "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.4, the same prefix again", {"model": "glm-5.4", "messages": cache("t"), "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low"}, False),
        ("glm-5.3-flash, streamed, include_usage", {"model": "glm-5.3-flash", "messages": Q1, "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low", "stream": True, "stream_options": {"include_usage": True}}, True),
        ("glm-5.4, streamed, include_usage", {"model": "glm-5.4", "messages": Q1, "max_tokens": CAP, "thinking": THINK, "reasoning_effort": "low", "stream": True, "stream_options": {"include_usage": True}}, True),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=CODING)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    url = base + "/chat/completions"
    key = read_key()
    kind = "coding" if "/coding/" in base else "standard"
    rows, streak = [], 0
    for label, body, stream in cases():
        if streak >= 2:
            rows.append({"label": label, "utc": "-", "request": shown(body), "status": "not sent", "seconds": 0, "headers": {}, "response": "not sent: two refusals (HTTP 401, 403 or 429) came in a row"})
            continue
        row = req(url, key, label, body, stream)
        rows.append(row)
        streak = streak + 1 if row["status"] in REFUSED else 0
        print("%-70s HTTP %-4s %5.1f s  %s" % (row["label"], row["status"], row["seconds"], summarize(row)[:150]), flush=True)
        if label.endswith("first time"):
            time.sleep(2)                                      # the implicit cache needs a moment to take the prefix
    local = datetime.date.today().strftime("%Y%m%d")
    results = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")
    stem = "zai-api-observations-%s%s" % ("coding-" if kind == "coding" else "", local)
    out = args.out
    if not out:
        n, out = 1, os.path.join(results, stem + ".md")
        while os.path.exists(out):
            n += 1
            out = os.path.join(results, "%s-%d.md" % (stem, n))
    elif os.path.exists(out):
        raise SystemExit("%s exists: nothing is overwritten" % out)
    day_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    lines = ["# What z.ai's %s endpoint answered (local date %s; the UTC time of every request is in its record)" % ("Coding Plan" if kind == "coding" else "pay-as-you-go", datetime.date.today().isoformat()), "",
             "Written by `stack/zai_observe.py` on UTC %s. Endpoint `POST %s`. Headers sent: `Authorization: Bearer ****` (the key is masked, never written), `Content-Type: application/json`. The Coding Plan's quota is shared with the live service; the requests are sent one at a time." % (day_utc, url), "",
             "| request | HTTP | seconds | what the answer held |", "|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %s | %s | %s |" % (r["label"], r["status"], r["seconds"], summarize(r).replace("|", "/").replace("\n", " ")[:260]))
    lines += ["", "## Verbatim", ""]
    for r in rows:
        lines += ["### %s" % r["label"], "", "- UTC time of the request: %s; HTTP status: %s; seconds: %s" % (r["utc"], r["status"], r["seconds"]),
                  "- response headers that matter: %s" % (json.dumps(r["headers"], ensure_ascii=False) if r["headers"] else "none"),
                  "- request body as sent:", "", "```json", r["request"], "```", "", "- response body as received:", "", "```json", r["response"], "```", ""]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("written:", os.path.abspath(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
