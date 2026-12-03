# The frozen analysis of the counted tier-1 runs

Produced on 2026-12-03 at 17:15 UTC by `stack/analyze_tier1.sh` (one command: `arch_static.py`, `arch_analyze.py` at its frozen defaults, `reconcile_calls.py` per model, the records' sha256) after the last counted block (Q) had finished and with no hosted request running.

- Input: the counted file `arch-main.jsonl`, 659 complete lines, sha256 `72563f21644783c90bb8dfe14c7ba1606084b6adb8fbdf959cde9ffd332ca403` (`records.sha256`).
- `analysis/`: the frozen analysis's own outputs (`report.txt` with sections 1-14 and the readings of the design, `analysis.json`, five CSVs, three charts).
- `prices.json`: the frozen price list plus one derived entry, `bmax` priced like `b` (the same model at the same list price; the frozen analysis prices by model alias and would count cell 2b at $0). The frozen price file is untouched.
- `reconcile-h.txt`, `reconcile-b.txt`, `reconcile-bmax.txt`, `reconcile-q.txt`: the records against the gateway log, per model. They sit beside the frozen analysis and do not replace its numbers.
- `static.json`: the safety surface and engineering measures of `arch_static.py`.
- `gates/gate-after-{h,b,bmax,q}.txt`: what `count.sh` printed and saved when each counted block ended (`count_report.py`): attempts, the first and last attempt's time (the block's duration), model calls, tokens, the list-price estimate. Copied unchanged from the stack's `results/`.
- `scan_writer_system_bytes.py` and its output `writer-system-bytes.txt`: which writer (system-prompt size in the gateway log's request rows) the calls flagged by the reconciliation belong to, and the `max_tokens` that the session and writer requests carried to the provider (per alias and role). The gateway log itself is not committed; the output holds counts only. (The log read on 2026-12-03 after the Q block also holds the mock-model plumbing calls of the tier-2 entry made since; the lines about the flagged calls of B, 2b and Q are not affected, the totals in its first two lines are.)
- `copies.sha256`: the sha256 of every committed file in this directory (the copies differ from the originals in the stack only in the shortened paths, so their sha256 differ from the originals').
- Home-directory paths in the copies are shortened to `~/tai-arch/`; nothing else differs from the originals.
- Money is a list-price estimate; the Coding Plan is not billed per token.
