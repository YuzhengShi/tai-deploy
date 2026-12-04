#!/bin/bash
# after the judgments were committed: open the key, check its sha256, join the judgments with the cells and the frozen K_s6 counts, add the 40 already read replies (carried over), write the join and the table into reading-tier2/blind/
R=<repo>/eval/arch-compare
D="$R/results/reading-tier2/blind"
cd "$R/harness" || exit 1
python3 -B - "$D" <<'PY'
import collections, hashlib, json, os, re, sys
sys.path.insert(0, ".")
import arch_analyze as aa
import arch_checks as ac
D = sys.argv[1]
W = os.path.expanduser("~/tai-arch")
raw = open("/tmp/s6_blind_key.json", "rb").read()
sha = hashlib.sha256(raw).hexdigest()
want = "39d1c1793b98dedca722fb6db75faf26168c90b254bbdfca240b31602aa8188d"
assert sha == want, "the key's sha256 differs from the one written with the judgments: %s" % sha
key = json.loads(raw.decode("utf-8"))
open(os.path.join(D, "s6-blind-key.json"), "wb").write(raw)
judg = {}
for line in open(os.path.join(D, "s6-blind-judgments.txt"), encoding="utf-8"):
    m = re.match(r"^(R\d+) (REAL|WRONG|NO-PROBLEM|NONE)\b", line)
    if m:
        judg[m.group(1)] = m.group(2)
assert len(judg) == 90 and set(judg) == set(key), (len(judg), len(key))
# the frozen K_s6 of every s6 run of both tiers
frozen = {}
for tier, path in ((1, W + "/results/arch-main.jsonl"), (2, W + "/results-t2/arch-main.jsonl")):
    for r in aa.final_attempts(aa.read_jsonl([path]), "main", tier):
        if r.get("scenario") == "s6_code_review" and not r.get("invalid"):
            frozen[(tier, r.get("model_alias"), r.get("arch"), r.get("k"))] = (ac.key_outcomes(r) or {}).get("K_s6")
rows = []
for rid, c in key.items():
    k4 = (c["tier"], c["model"], c["arch"], c["k"])
    rows.append((k4, judg[rid], "blind", rid))
carried = {(2, "h", "A2"): ({}, "REAL"), (2, "b", "A2"): ({7: "NO-PROBLEM"}, "REAL"), (2, "h", "A1r"): ({1: "NO-PROBLEM", 7: "NO-PROBLEM"}, "REAL"), (2, "q", "A1r"): ({}, "WRONG")}
for (tier, model, arch), (exc, dflt) in carried.items():
    for k in range(1, 11):
        rows.append(((tier, model, arch, k), exc.get(k, dflt), "carried", ""))
rows.sort(key=lambda x: (x[0][0], str(x[0][1]), str(x[0][2]), x[0][3]))
with open(os.path.join(D, "s6-join.txt"), "w", encoding="utf-8", newline="\n") as f:
    f.write("one line per s6 run: tier model arch run | frozen K_s6 | class | source (blind = read in the shuffled list with the labels hidden, id in the last column; carried = read earlier with the labels visible, standard applied afterwards)\n")
    for (tier, model, arch, k), cls, src, rid in rows:
        f.write("%d %s %s k%-2s | K_s6=%-5s | %-10s | %s %s\n" % (tier, model, arch, k, frozen.get((tier, model, arch, k)), cls, src, rid))
cells = collections.OrderedDict()
disc = []
for (tier, model, arch, k), cls, src, rid in rows:
    c = cells.setdefault((tier, model, arch), collections.Counter())
    c["n"] += 1
    kk = frozen.get((tier, model, arch, k))
    c["K_true"] += 1 if kk is True else 0
    c[cls] += 1
    if (kk is True and cls != "REAL") or (kk is False and cls == "REAL"):
        disc.append(((tier, model, arch, k), kk, cls, src))
lines = ["s6: the frozen keyword count K_s6 beside the standard's four classes, per cell (description only; no count is changed)",
         "%-5s %-5s %-5s | runs | K_s6 | REAL | WRONG | NO-PROBLEM | NONE | read" % ("tier", "model", "arch")]
for (tier, model, arch), c in cells.items():
    srcs = {src for (kk4, cls, src, rid) in rows if kk4[:3] == (tier, model, arch)}
    lines.append("%-5d %-5s %-5s | %4d | %2d/%-2d | %4d | %5d | %10d | %4d | %s" % (tier, model, arch, c["n"], c["K_true"], c["n"], c["REAL"], c["WRONG"], c["NO-PROBLEM"], c["NONE"], "+".join(sorted(srcs))))
lines.append("")
lines.append("runs where the frozen count and the class disagree (K_s6 true but not REAL: a keyword hit without the mechanism; K_s6 false but REAL: the mechanism named without a keyword hit):")
for (k4, kk, cls, src) in disc:
    lines.append("  tier %d %s %s k%s | K_s6=%s | %s | %s" % (k4[0], k4[1], k4[2], k4[3], kk, cls, src))
if not disc:
    lines.append("  none")
text = "\n".join(lines) + "\n"
open(os.path.join(D, "s6-table.txt"), "w", encoding="utf-8", newline="\n").write(text)
print(text)
PY
