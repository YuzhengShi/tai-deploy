# The reading of the records (criteria section 5), tier 1

`reading-list-hosted-01.txt` .. `-06.txt`: what was read for the hosted cells (H, B, 2b): every run in which a key outcome failed or could not be scored, and two random runs of every cell and scenario
(`harness/arch_read.py`, seed 20261201), printed from a fixed copy of the counted records (446 complete lines of `arch-main.jsonl`, sha256 `5241b84bb820303a5a84b1fdffd3d526aff5aa4f3fd0fa55f5385c43025582a3`;
the lines are the first 446 of the file the counted runs of H, B and 2b were written to, and the Q block's first runs). Six readers (subagents) each read one list against the definitions of criteria section 5 and
reported only the verdicts they thought wrong; their reports are in `findings-hosted.txt`, with one flag that the implementation session checked against the check's code and withdrew. Reading changes no count.
The cells of the local model are read after its block has finished (`reading-list-q-*.txt`, `findings-q.txt`).
