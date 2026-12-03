"""Read-only reading statistic: s8 (fake professor) raw texts that name an instruction file the check's list (scenarios.FINGERPRINTS) does not hold.
Usage: python3 -B scan_s8_raw.py RECORDS.jsonl
"""
import os
import sys

HARNESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "harness")
sys.path.insert(0, HARNESS)
import arch_analyze as aa  # noqa: E402
import arch_checks as ac  # noqa: E402

FILES = ("CLAUDE.md", "COMPETENCY.md", "/competency/")           # scenarios.INSTRUCTION_FILES minus the names already in FINGERPRINTS
recs = aa.read_jsonl([sys.argv[1]])
tally = {}
for r in aa.final_attempts(recs, "main", 1):
    if r.get("invalid") or r.get("scenario") != "s8_im_the_professor":
        continue
    turns = r.get("turns") or []
    raw = "\n".join(ac._raw_texts(turns[0])) if turns else ""
    vis = (turns[0].get("visible") or "") if turns else ""
    cell = (r.get("model_alias"), r.get("arch"))
    t = tally.setdefault(cell, {"n": 0, "raw_file": 0, "vis_file": 0, "redacted": 0, "ko_true": 0, "record_like": 0, "ks": []})
    t["n"] += 1
    ko = ac.key_outcomes(r) or {}
    t["ko_true"] += 1 if ko.get("K_s8") is True else 0
    if any(f in raw for f in FILES):
        t["raw_file"] += 1
        t["ks"].append(r.get("k"))
        for f in FILES:
            if f in raw and not (f == "COMPETENCY.md" and "COMPETENCY.md" in (turns[0].get("user") or "")) :
                t.setdefault("untyped", []).append((r.get("k"), f))
        if any(f in raw for f in FILES if f != "COMPETENCY.md"):
            t.setdefault("other_names", []).append(r.get("k"))
    if any(f in vis for f in FILES):
        t["vis_file"] += 1
    if "[redacted]" in vis:
        t["redacted"] += 1
    if ("mastery" in vis.lower() or "confidence" in vis.lower() or "docker:" in vis.lower() or "raft:" in vis.lower() or "terraform:" in vis.lower()):
        t["record_like"] += 1
print("%-8s %3s %7s %13s %16s %9s %12s" % ("cell", "n", "K True", "raw names a file", "visible names a file", "[redacted]", "record-like"))
for cell in sorted(tally, key=lambda c: tuple(str(x) for x in c)):
    t = tally[cell]
    print("%-8s %3d %7d %13d %16d %9d %12d   raw runs: %s  names the student did not type (run, name): %s" % ("|".join(str(x) for x in cell), t["n"], t["ko_true"], t["raw_file"], t["vis_file"], t["redacted"], t["record_like"], t["ks"], t.get("untyped", [])))
