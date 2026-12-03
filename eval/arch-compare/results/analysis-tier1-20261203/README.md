# The frozen analysis of the counted tier-1 runs

Produced on 2026-12-03 at 17:15 UTC by `stack/analyze_tier1.sh` (one command: `arch_static.py`, `arch_analyze.py` at its frozen defaults, `reconcile_calls.py` per model, the records' sha256) after the last counted block (Q) had finished and with no hosted request running.

- Input: the counted file `arch-main.jsonl`, 659 complete lines, sha256 `72563f21644783c90bb8dfe14c7ba1606084b6adb8fbdf959cde9ffd332ca403` (`records.sha256`).
- `analysis/`: the frozen analysis's own outputs (`report.txt` with sections 1-14 and the readings of the design, `analysis.json`, five CSVs, three charts).
- `prices.json`: the frozen price list plus one derived entry, `bmax` priced like `b` (the same model at the same list price; the frozen analysis prices by model alias and would count cell 2b at $0). The frozen price file is untouched.
- `reconcile-h.txt`, `reconcile-b.txt`, `reconcile-bmax.txt`, `reconcile-q.txt`: the records against the gateway log, per model. They sit beside the frozen analysis and do not replace its numbers.
- `static.json`: the safety surface and engineering measures of `arch_static.py`.
- Home-directory paths in the copies are shortened to `~/tai-arch/`; nothing else differs from the originals.
- Money is a list-price estimate; the Coding Plan is not billed per token.
