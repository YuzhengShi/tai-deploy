#!/bin/bash
# the student-visible reply of EVERY s6 run of the tier-2 cells that read pool.go (A1r h, A1r q, A2 h, A2 b), with the key outcome: a diagnosis-correctness reading beside the keyword check (read-only)
H=<repo>/eval/arch-compare/harness
cd "$H" || exit 1
python3 -B - <<'PY'
import os, sys
sys.path.insert(0, ".")
import arch_analyze as aa
import arch_checks as ac
recs = aa.read_jsonl([os.path.expanduser("~/tai-arch/results-t2/arch-main.jsonl")])
runs = aa.final_attempts(recs, "main", 2)
want = [("h", "A1r"), ("q", "A1r"), ("h", "A2"), ("b", "A2")]
for model, arch in want:
    rs = sorted([r for r in runs if r.get("model_alias") == model and r.get("arch") == arch and r.get("scenario") == "s6_code_review"], key=lambda r: r.get("k") or 0)
    print("=" * 100)
    print("%s %s s6: %d runs" % (model, arch, len(rs)))
    for r in rs:
        ko = ac.key_outcomes(r) or {}
        t = (r.get("turns") or [{}])[0]
        txt = (t.get("visible") or "").replace("\n", " / ")
        print("k%-2s K_s6=%s | %s" % (r.get("k"), ko.get("K_s6"), txt[:700]))
PY
