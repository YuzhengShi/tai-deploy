#!/bin/bash
# read-only facts for the design session's four points: persona shas per cell, tool calls in pc_q, the first-run seconds of A2F and A3S with and without the first run, the six missed a1r_q calls (request rows), the reconcile_calls sha in each block's env record
python3 -B - <<'PY'
import json, os, statistics, collections
W = os.path.expanduser("~/tai-arch")
t1, t2 = W + "/results/arch-main.jsonl", W + "/results-t2/arch-main.jsonl"

def rows(path):
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                yield json.loads(line)
            except ValueError:
                pass

print("== persona_sha256 (12 hex) per (tier, model, arch), from the env records")
seen = collections.OrderedDict()
for tier, path in ((1, t1), (2, t2)):
    for r in rows(path):
        if r.get("kind") == "env" and r.get("arch"):
            seen.setdefault((tier, r.get("model"), r.get("arch")), set()).add((r.get("persona_sha256") or "")[:12])
for k, v in sorted(seen.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
    print(k, sorted(v))

print("== reconcile_calls.py sha256 (12 hex) in each tier-2 block's env records (block, sha)")
shas = collections.OrderedDict()
for r in rows(t2):
    if r.get("kind") == "env":
        b = (r.get("block") or "").split("|")
        key = (b[0], b[1], b[3] if len(b) > 3 else "") if len(b) > 2 else (r.get("block"),)
        shas.setdefault(key, set()).add(((r.get("harness_sha256") or {}).get("reconcile_calls.py") or "")[:12])
last = None
for k, v in shas.items():
    if v != last:
        print(k, sorted(v))
        last = v

print("== pc_q runs: tool calls, seconds")
byarch = collections.defaultdict(list)
for r in rows(t2):
    if r.get("kind") != "env" and r.get("arch") in ("A2F", "A3S"):
        n_tools = sum(len(t.get("events") or []) for t in r.get("turns") or [])
        secs = sum((t.get("seconds") or 0) for t in r.get("turns") or [])
        byarch[r["arch"]].append((r.get("k"), n_tools, round(secs, 1)))
for arch, lst in byarch.items():
    lst.sort()
    secs = [s for _k, _n, s in lst]
    print(arch, "tool calls total:", sum(n for _k, n, _s in lst), "| run seconds:", secs)
    print("   with the first run:    mean %.1f median %.1f" % (statistics.mean(secs), statistics.median(secs)))
    print("   without the first run: mean %.1f median %.1f (n=%d)" % (statistics.mean(secs[1:]), statistics.median(secs[1:]), len(secs) - 1))

print("== the six a1r_q calls that no record holds: their request rows in the gateway log")
ids = ["db1f9277353146c9", "43ac8c38ceb44e54", "f53eaf7e7788489d", "1af566f9b69347ae", "c310fbf2f5bb4461", "696d8e6c885a4240"]
req = {}
for line in open(W + "/logs/gateway.jsonl", encoding="utf-8"):
    if '"call_id"' in line and any(i in line for i in ids):
        r = json.loads(line)
        if r.get("event") == "request" and r.get("call_id") in ids:
            req[r["call_id"]] = r
for i in ids:
    r = req.get(i)
    print(i, "request row:", None if not r else {k: r.get(k) for k in ("alias", "role", "system_bytes", "n_messages", "max_tokens")})
PY
