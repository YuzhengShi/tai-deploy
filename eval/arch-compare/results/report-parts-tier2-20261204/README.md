# report-parts-tier2-20261204

The hand-written parts of `../results-tier2-20261204.md` (everything else in that report is assembled by `harness/make_report_t2.py` from the analysis outputs, with the lines or files each number comes from).

| file | goes into | what it is |
|---|---|---|
| `narrative.md` | the summary (after section 0) | six readings of the tier-2 cells, descriptive, with the numbers' sources; `{{L:n}}` becomes the lines of section n of the tier-2 analysis's report |
| `not-run.txt` | section 1 | what tier 2 did not run (patrol, s10, the concurrency probe, the blind reading) |
| `reading.md` | section 7 | the reading of 110 runs (criteria section 5's rule, `harness/arch_read.py --tier 2`, seed 20261201) and of all 40 s6 replies of the four cells that read pool.go |
| `limitations.md` | section 8 | the limits, in the order of the criteria's section 9 style |

Language: Chinese prose (as the criteria). The report is refused by `make_report_t2.py` when its text holds a key, an address, a host or user name of the author's machines, or a mention of the other use of the plan (`make_report.FORBIDDEN`).
