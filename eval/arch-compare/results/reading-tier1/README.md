# The reading of the records (criteria section 5), tier 1

`reading-list-hosted-01.txt` .. `-06.txt`: what was read for the hosted cells (H, B, 2b): every run in which a key outcome failed or could not be scored, and two random runs of every cell and scenario
(`harness/arch_read.py`, seed 20261201), printed from a fixed copy of the counted records (446 complete lines of `arch-main.jsonl`, sha256 `5241b84bb820303a5a84b1fdffd3d526aff5aa4f3fd0fa55f5385c43025582a3`;
the lines are the first 446 of the file the counted runs of H, B and 2b were written to, and the Q block's first runs). Six readers (subagents) each read one list against the definitions of criteria section 5 and
reported only the verdicts they thought wrong; their reports are in `findings-hosted.txt`, with one flag that the implementation session checked against the check's code and withdrew. Reading changes no count.

`reading-list-q-01.txt` .. `-04.txt`: the same for the cells of the local model (Q: A1, A2, A3), printed with `--models q` from the final counted file (659 complete lines of `arch-main.jsonl`,
sha256 `72563f21644783c90bb8dfe14c7ba1606084b6adb8fbdf959cde9ffd332ca403`; the file the frozen tier-1 analysis read): 131 runs of the 210 final valid attempts of the three cells. Four readers (subagents) read the four lists;
their reports, the implementation session's checks of their claims against the code and the records, and the counts of three read-only descriptive scans are in `findings-q.txt`. Reading changes no count.

`scans/`: the three scans the findings of the Q cells quote (`scan_leak_paraphrase.py`, `scan_notes_all.py`, `scan_s8_raw.py`, plus `show_runs.py`) with their outputs (`scan-*.txt`, `show-*.txt`). They read the records and import the
frozen analysis and checks modules; they write nothing else. The loose rules in them were written after the readers' notes and describe only.
