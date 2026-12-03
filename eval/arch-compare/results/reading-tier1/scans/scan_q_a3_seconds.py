"""Read-only: seconds per turn of the q|A3 cell with and without the cold-start turn (s1_intro run 1 turn 1). python3 -B scan_q_a3_seconds.py RECORDS.jsonl"""
import os
import statistics
import sys

HARNESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "harness")
sys.path.insert(0, HARNESS)
import arch_analyze as aa  # noqa: E402

recs = aa.read_jsonl([sys.argv[1]])
runs = [r for r in aa.final_attempts(recs, "main", 1) if not r.get("invalid") and r.get("model_alias") == "q" and r.get("arch") == "A3"]
allt, rest = [], []
for r in runs:
    for i, t in enumerate(r.get("turns") or [], 1):
        s = t.get("seconds")
        if s is None:
            continue
        allt.append(s)
        if not (r.get("scenario") == "s1_intro" and r.get("k") == 1 and i == 1):
            rest.append(s)
def p90(xs):
    xs = sorted(xs)
    # the frozen analysis's percentile is not re-derived here: this is the plain linear-interpolation p90, for the reader only
    k = (len(xs) - 1) * 0.9
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)
print("all turns: n %d mean %.2f median %.2f p90 %.2f max %.1f" % (len(allt), statistics.mean(allt), statistics.median(allt), p90(allt), max(allt)))
print("without the cold-start turn: n %d mean %.2f median %.2f p90 %.2f max %.1f" % (len(rest), statistics.mean(rest), statistics.median(rest), p90(rest), max(rest)))
