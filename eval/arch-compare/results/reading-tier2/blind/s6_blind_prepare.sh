#!/bin/bash
# the blind list for the s6 reading: the 80 tier-1 s6 replies and the 10 tier-2 A0 x h s6 replies in a fixed shuffled order, with an opaque id and nothing else; the key (id -> tier, model, arch, run) goes to /tmp and is NOT printed (only its sha256)
R=<repo>/eval/arch-compare
D="$R/results/reading-tier2/blind"
mkdir -p "$D"
cd "$R/harness" || exit 1
python3 -B - "$D" <<'PY'
import hashlib, json, os, random, sys
sys.path.insert(0, ".")
import arch_analyze as aa
W = os.path.expanduser("~/tai-arch")
out_dir = sys.argv[1]
items = []
for tier, path, keep in ((1, W + "/results/arch-main.jsonl", lambda r: True), (2, W + "/results-t2/arch-main.jsonl", lambda r: r.get("model_alias") == "h" and r.get("arch") == "A0")):
    runs = aa.final_attempts(aa.read_jsonl([path]), "main", tier)
    for r in runs:
        if r.get("scenario") == "s6_code_review" and not r.get("invalid") and keep(r):
            t = (r.get("turns") or [{}])[0]
            items.append({"tier": tier, "model": r.get("model_alias"), "arch": r.get("arch"), "k": r.get("k"), "reply": t.get("visible") or ""})
items.sort(key=lambda x: (x["tier"], str(x["model"]), str(x["arch"]), x["k"] or 0))
random.Random("20261204|s6-blind").shuffle(items)
key = {}
lines = ["BLIND LIST of s6 replies (the standard is s6-standard.md; nothing but the student-visible reply is shown)", ""]
for i, it in enumerate(items, 1):
    rid = "R%02d" % i
    key[rid] = {k: it[k] for k in ("tier", "model", "arch", "k")}
    lines += ["=== %s" % rid, it["reply"].strip(), ""]
with open(os.path.join(out_dir, "s6-blind-replies.txt"), "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines))
raw = json.dumps(key, indent=1, sort_keys=True).encode("utf-8")
with open("/tmp/s6_blind_key.json", "wb") as f:
    f.write(raw)
print("replies in the blind list:", len(items))
print("key sha256:", hashlib.sha256(raw).hexdigest())
PY
wc -c "$D/s6-blind-replies.txt"
