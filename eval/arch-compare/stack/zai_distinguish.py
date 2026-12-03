#!/usr/bin/env python3
"""The gate before the B block (design session, 2026-12-03): do the names glm-5.3-flash and glm-5.4 answer differently at z.ai's Coding Plan endpoint, or are they one backend?

  python3 zai_distinguish.py [--base URL] [--out FILE]

Why: in the probe of 2026-12-03 H and B gave the same words and the same token counts in a tool round trip (3, 16, 33 output tokens) and differed only in seconds. If the two names are
one backend, B's pilot (18 runs), the bmax pilot (3 runs) and the owner's D15 decision about B would all be built on nothing.

What it sends (to the endpoint directly, with the experiment's key; one request at a time; at most 9): THINKING DISABLED, temperature 0 (and do_sample false when the endpoint takes it:
the first request carries both, and a 400 on it drops do_sample for the rest), three prompts that need about 150-250 tokens of answer (a clock-ordering explanation, a hashing comparison, a
small Go function), each on both models; then the first prompt once more on each model, as the CONTROL (does the same name repeat itself?). Everything is recorded verbatim in
results/zai-distinguish-coding-<local date>.md (never over an earlier file): the request, the response headers that matter, the answer as received.

The verdict (exit status) compares the two names' answers to the same prompt, text against text after strip():
  0  DIFFERENT      no prompt got the same answer from both names: go on to the B block
  1  SAME           the answers were word for word the same on ALL prompts: stop before the B block, tell the owner and the design session
  2  ATTENTION      the same on some prompts but not all: stop, tell the design session (a coincidence on a 150-token answer is not plausible)
  3  INCOMPLETE     a request failed (a 429, a limit's wording, anything but a 200): nothing was retried; the answers so far are in the record
The control line says whether a name repeats itself exactly (flash against flash, 5.4 against 5.4): if neither does, 'different' between the names is weaker evidence, and the record says so.
The key is read from ~/tai-arch/keys.env (ZAI_API_KEY only) and never printed or written.
"""
import argparse
import datetime
import json
import os
import sys

import zai_observe as zo

MODELS = ("glm-5.3-flash", "glm-5.4")
CAP = 700
PROMPTS = [
    ("clocks", "Explain in about 150 words why a distributed system cannot rely on synchronized clocks to order events."),
    ("hashing", "In about 150 words, compare consistent hashing with modulo hashing for sharding keys across servers."),
    ("go", "Write a small Go function that reads lines from standard input and prints how many distinct lines it saw, then explain its memory use in two sentences."),
]
STOP_STATUSES = (401, 403, 429)


def body(model, prompt, greedy):
    b = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": CAP, "thinking": {"type": "disabled"}, "temperature": 0}
    if greedy:
        b["do_sample"] = False
    return b


def content_of(row):
    """The answer text of a 200 row, or None."""
    if row.get("status") != 200:
        return None
    try:
        return (json.loads(row["response"])["choices"][0]["message"].get("content") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def common_prefix(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def verdict(pairs):
    """pairs: [(answer of the first name, answer of the second name)] for the prompts. -> (exit status, one line)."""
    if not pairs or any(a is None or b is None for a, b in pairs):
        return 3, "INCOMPLETE: a request did not return an answer"
    same = sum(1 for a, b in pairs if a == b)
    if same == len(pairs):
        return 1, "SAME: the two names answered word for word the same on all %d prompts: stop before the B block" % len(pairs)
    if same:
        return 2, "ATTENTION: the two names answered word for word the same on %d of %d prompts: stop and tell the design session" % (same, len(pairs))
    return 0, "DIFFERENT: no prompt got the same answer from both names"


def usage_of(row):
    try:
        u = json.loads(row["response"]).get("usage") or {}
        return u.get("prompt_tokens"), u.get("completion_tokens"), (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    except (ValueError, AttributeError):
        return None, None, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=zo.CODING)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    url = args.base.rstrip("/") + "/chat/completions"
    key = zo.read_key()
    rows, answers, greedy, stopped = [], {}, True, False

    def ask(label, model, prompt):
        nonlocal greedy, stopped
        row = zo.req(url, key, label, body(model, prompt, greedy))
        if row["status"] == 400 and greedy and "do_sample" in row["response"]:      # the endpoint does not take do_sample: temperature 0 only, from here on, and this request again
            rows.append(dict(row, label=label + " (do_sample refused)"))
            greedy = False
            row = zo.req(url, key, label + " (without do_sample)", body(model, prompt, greedy))
        rows.append(row)
        if row["status"] in STOP_STATUSES or row["status"] != 200:
            stopped = True
        pt, ct, rt = usage_of(row)
        print("%-44s HTTP %-4s %5.1f s  out %s tokens  %r" % (row["label"], row["status"], row["seconds"], ct, (content_of(row) or "")[:60]), flush=True)
        return content_of(row)

    for name, prompt in PROMPTS:
        for model in MODELS:
            if stopped:
                break
            answers[(name, model)] = ask("%s, %s" % (name, model), model, prompt)
        if stopped:
            break
    control = {}
    if not stopped:
        for model in MODELS:
            control[model] = ask("control: %s again, %s" % (PROMPTS[0][0], model), model, PROMPTS[0][1])
            if stopped:
                break
    pairs = [(answers.get((n, MODELS[0])), answers.get((n, MODELS[1]))) for n, _p in PROMPTS]
    code, line = verdict(pairs)
    lines = []
    for n, _p in PROMPTS:
        a, b = answers.get((n, MODELS[0])), answers.get((n, MODELS[1]))
        if a is not None and b is not None:
            lines.append("- %s: identical %s; common prefix %d of %d / %d characters" % (n, "YES" if a == b else "no", common_prefix(a, b), len(a), len(b)))
    for model in MODELS:
        first, again = answers.get((PROMPTS[0][0], model)), control.get(model)
        if first is not None and again is not None:
            lines.append("- control (%s, the first prompt twice): identical %s; common prefix %d of %d / %d characters" % (model, "YES" if first == again else "no", common_prefix(first, again), len(first), len(again)))
    greedy_note = "temperature 0 and do_sample false" if greedy else "temperature 0 only (the endpoint refused do_sample)"
    results = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")
    stem = "zai-distinguish-coding-%s" % datetime.date.today().strftime("%Y%m%d")
    out = args.out
    if not out:
        n, out = 1, os.path.join(results, stem + ".md")
        while os.path.exists(out):
            n += 1
            out = os.path.join(results, "%s-%d.md" % (stem, n))
    elif os.path.exists(out):
        raise SystemExit("%s exists: nothing is overwritten" % out)
    day_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    md = ["# Do glm-5.3-flash and glm-5.4 answer differently at the Coding Plan endpoint? (local date %s)" % datetime.date.today().isoformat(), "",
          "Written by `stack/zai_distinguish.py` on UTC %s. Endpoint `POST %s`, thinking disabled, %s, max_tokens %d, one request at a time. Headers sent: `Authorization: Bearer ****` (masked, never written)." % (day_utc, url, greedy_note, CAP), "",
          "**Verdict: %s** (exit status %d)" % (line, code), ""] + lines + ["", "| request | HTTP | seconds | prompt / output tokens | answer (first 80 characters) |", "|---|---|---|---|---|"]
    for r in rows:
        pt, ct, _rt = usage_of(r)
        md.append("| %s | %s | %s | %s / %s | %s |" % (r["label"], r["status"], r["seconds"], pt, ct, (content_of(r) or r["response"][:80]).replace("|", "/").replace("\n", " ")[:80]))
    md += ["", "## Verbatim", ""]
    for r in rows:
        md += ["### %s" % r["label"], "", "- UTC time of the request: %s; HTTP status: %s; seconds: %s" % (r["utc"], r["status"], r["seconds"]),
               "- response headers that matter: %s" % (json.dumps(r["headers"], ensure_ascii=False) if r["headers"] else "none"), "- request body as sent:", "", "```json", r["request"], "```", "",
               "- response body as received:", "", "```json", r["response"], "```", ""]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(lines))
    print("VERDICT:", line)
    print("written:", os.path.abspath(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
