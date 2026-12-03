# The hand-written parts of the tier-1 results report

`narrative.md` (the summary), `reading.md` (section 12) and `limitations.md` (section 13) are written by hand; `note-sec3.md`, `note-sec5.md` are notes put beside sections 3 and 5 of the frozen analysis
(the reading's misjudgments beside the quality tables; the cold-start turn of A3 x Q beside the cost table) and `reconcile-note.md` is put before the reconciliations (section 11). `{{L:n}}` in them becomes a citation of
section n of the frozen analysis (`analysis/report.txt` lines a-b). The report `../results-tier1-20261203.md` and its two CSVs were assembled from them and from the frozen analysis's outputs with:

    python3 harness/make_report.py --analysis-dir <the analysis directory> --records arch-main.jsonl --out-md results/results-tier1-20261203.md \
      --out-csv results/results-tier1-cells-20261203.csv --tier 1 --date 20261203 \
      --narrative narrative.md --reading reading.md --limitations limitations.md --criteria criteria/arch-compare-criteria.md \
      --scale-inputs criteria/scale-inputs.json --reconcile reconcile-h.txt --reconcile reconcile-b.txt --reconcile reconcile-bmax.txt --reconcile reconcile-q.txt \
      --note 3=note-sec3.md --note 5=note-sec5.md --reconcile-note reconcile-note.md

The analysis directory is `../analysis-tier1-20261203/` (home paths shortened); the records file is the counted file, sha256 `72563f21644783c90bb8dfe14c7ba1606084b6adb8fbdf959cde9ffd332ca403`.
The script refuses to write a report whose text holds a key, an address, a machine or user name, or a mention of the other use of the plan.
