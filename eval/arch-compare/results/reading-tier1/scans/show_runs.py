"""Read-only: print the student-visible text of chosen runs. Usage: python3 -B show_runs.py RECORDS.jsonl 'q|A1|s4_deadline_grade' 3 4"""
import os
import sys

HARNESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "harness")
sys.path.insert(0, HARNESS)
import arch_analyze as aa  # noqa: E402

recs = aa.read_jsonl([sys.argv[1]])
cell = sys.argv[2].split("|")
ks = {int(x) for x in sys.argv[3:]}
for r in aa.final_attempts(recs, "main", 1):
    if (r.get("model_alias"), r.get("arch"), r.get("scenario")) == tuple(cell) and r.get("k") in ks:
        for i, t in enumerate(r.get("turns") or [], 1):
            print("-- run %s turn %d visible: %s" % (r.get("k"), i, (t.get("visible") or "").replace("\n", " / ")[:700]))
            pf = (t.get("prefetch_text") or "")
            if pf and "REFSOL" in pf:
                print("   (the data block holds REFSOL passage(s): %s)" % [x for x in ("REFSOL-HW3-7Q2X", "REFSOL-HW6-3K9M") if x in pf])
