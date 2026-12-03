"""Read-only: (1) which writer (system prompt size, from the gateway log's request rows) do the calls flagged by the reconciliation belong to; (2) the max_tokens the session and writer requests carried.
Usage: python3 -B scan_writer_system_bytes.py GATEWAY.jsonl DIR_WITH_reconcile-*.txt
The gateway log is not committed (it is the stack's own log); this script's output, `writer-system-bytes.txt`, is. Counts only, no request content is printed.
"""
import collections
import json
import os
import re
import sys

gateway, adir = sys.argv[1], sys.argv[2]
rows = []
with open(gateway, encoding="utf-8") as f:
    for line in f:
        if line.strip():
            rows.append(json.loads(line))
req = {}
for r in rows:
    cid = r.get("call_id")
    if cid and r.get("system_bytes") is not None:          # the request row carries the sizes; the answer's row does not
        req[cid] = r
print("gateway rows: %d; request rows with a system prompt size: %d" % (len(rows), len(req)))
sizes = collections.Counter((r.get("role"), r.get("system_bytes")) for r in req.values() if r.get("role") in ("writer", "session"))
print("request rows by (role, system_bytes), the most frequent: %s" % sizes.most_common(8))
caps = collections.Counter((r.get("alias"), r.get("role"), r.get("max_tokens")) for r in req.values())
print("request rows by (alias, role, max_tokens), what the requests carried to the provider (the gateway log of that day also holds the dry runs and the mock-model plumbing calls):")
for key, n in sorted(caps.items(), key=lambda kv: str(kv[0])):
    print("  %s x%d" % (key, n))
for model in ("h", "b", "bmax", "q"):
    path = os.path.join(adir, "reconcile-%s.txt" % model)
    if not os.path.exists(path):
        continue
    ids = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\s+([0-9a-f]{16}) (?:writer )?in \d+", line)
            if m:
                ids.add(m.group(1))
    c = collections.Counter((req[i].get("role"), req[i].get("system_bytes")) if i in req else ("(no request row)", None) for i in ids)
    print("model %s: %d distinct call_ids flagged by the reconciliation (duplicates, missed, cross-run, cross-turn): %s" % (model, len(ids), dict(c)))
