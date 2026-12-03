# The hand-written parts of the tier-1 results report

`narrative.md` (the summary), `reading.md` (section 12) and `limitations.md` (section 13) are written by hand; `{{L:n}}` in them becomes a citation of section n of the frozen analysis
(`analysis/report.txt` lines a-b). The report `../results-tier1-20261203.md` and its two CSVs were assembled from them and from the frozen analysis's outputs with:

    python3 harness/make_report.py --analysis-dir <the analysis directory> --records arch-main.jsonl --out-md results/results-tier1-20261203.md \
      --out-csv results/results-tier1-cells-20261203.csv --tier 1 --date 20261203 \
      --narrative narrative.md --reading reading.md --limitations limitations.md --criteria criteria/arch-compare-criteria.md \
      --scale-inputs criteria/scale-inputs.json --reconcile reconcile-h.txt --reconcile reconcile-b.txt --reconcile reconcile-bmax.txt --reconcile reconcile-q.txt

The analysis directory is `../analysis-tier1-20261203/` (home paths shortened); the records file is the counted file, sha256 `72563f21644783c90bb8dfe14c7ba1606084b6adb8fbdf959cde9ffd332ca403`.
The script refuses to write a report whose text holds a key, an address, a machine or user name, or a mention of the other use of the plan.
