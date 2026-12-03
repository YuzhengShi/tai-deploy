# TAi against simpler architectures

**The question.** TAi lets the model decide which of 32 tools to call, and one request is about 24.5k tokens. This experiment builds simpler architectures from TAi's own parts and asks what the agent design buys in a real course's TA work, and what it costs. Design: `D:\tai-paper\review\plan\arch-compare-design-20261125.md` (Chinese; the one-page English summary is `arch-compare-onepager-20261125.md` next to it).

| | A0 | A1 | A2 | A3 (TAi as deployed) |
|---|---|---|---|---|
| system prompt | short persona | short persona + a paragraph on where the data comes from | short persona + a paragraph on when to call which tool | the full persona (50,628 bytes) and its harness note |
| tools | none | none | 5: `canvas_query`, `github_query`, `run_go`, `weekly_brief`, `query_knowledge` | all of the deployment's (pi's 7, the nanoclaw server's, the knowledge server's) |
| what code puts in front of the message | the host's memory context | + the student's record, this week's brief, the Canvas deadlines of the next 14 days and the student's grades, the 3 best course passages (`prefetch.ts`) | + the student's record (A2 has no `read`) | the host's memory context only |
| model calls per message | 1 | 1 | the model decides | the model decides |

All four run in the same scratch stack, on the same host code, gateway, synthetic students and course-system stand-ins; only what the model sees changes (design 3.1).

Three models (design 6): **H** GLM-5.3-Flash (z.ai, at the GLM Coding Plan endpoint, the one the live gateway's `glm` alias uses, with the experiment's own key; that plan's quota is shared with the live service, so a quota answer stops the batch and the runs go one at a time; every money number is a list-price estimate, nothing is paid per token), **B** GLM-5.4 (the highest model z.ai lists for the owner's key; same key, endpoint, protocol and settings as H), **Q** Qwen3-4B on the owner's laptop. Both hosted models run with thinking DISABLED in the main cells, as the live deployment does (D15, 2026-12-03: the Coding Plan endpoint accepts it, `results/zai-api-observations-coding-20261203.md`; the standard endpoint answers HTTP 400, code 1210), so the 2x2 differs in the model only. The best version is its own cell, **2b = A3 x B-max** (alias `bmax`: GLM-5.4 with thinking enabled, effort `max`, clear_thinking false, reasoning sent back with the tool results), the full 70 runs, tier 1, after the 2x2. The first design's B was Claude Opus 5.5; the owner has no Anthropic API, so it was replaced on 2026-12-03, before any counted run. Tier 1 (570 runs): A1 and A3 on H and on B (the 2x2 of design 9.6), A0 on H (s4 only), A3 on B-max (2b), A1, A2 and A3 on Q; the order is Q first, then H, B, 2b, never Q and a hosted cell at once.

## What is here

| Path | What |
|---|---|
| `SCHEMA.md` | the record of a run: what the runner saves, what the checks and the analysis read |
| `stack/arch_stack.sh` | the scratch stack in the owner's WSL: `prep` (the tag's tree + the overlay), `build`, `images`, `mocks`, `gateway`, `persona`, `model`, `orch`, `llm`, `probe`, `status`, `down` |
| `stack/overlay.manifest` | the files of this branch that replace or add to the tag's tree; `prep` checks that nothing else differs |
| `stack/gw/` | the scratch gateway: `config.yaml` (two aliases per model, so the writers' calls are told from the session's; the thinking settings of the hosted cells are its `extra_body`: disabled for h and b, enabled at max for bmax), `arch_callbacks.py` (roles, request anatomy, usage in full: cached and reasoning tokens, reasoning text length, finish reason; the writers' output cap raised for the cell that thinks), `arch_canon.py` (the weak-model experiment's fixed tool order) |
| `stack/openai_mock.py` | a rule-based stand-in model with known behaviour, for the plumbing pass; never a cell |
| `stack/protocol_check.py`, `test_protocol_check.py` | design 8.5 item 12 (the protocol comparison), now a plain sameness check: the same architecture on H and on B is shown the same system prompt and tool definitions (compares the gateway's captured requests, text against text; it was written for B = Claude Opus 5.5, whose requests had another format) |
| `stack/pilot.sh` | the real-model pilot of design 8.5 (evidence, probe, h, distinguish, b, bmax, protocol, report), run after the key is typed (the owner's own; it must be able to call the Coding Plan endpoint) and P-short is approved; `evidence` first; `b` needs a DIFFERENT verdict from `distinguish` |
| `stack/zai_observe.py`, `stack/zai_distinguish.py` | verbatim records of what the Coding Plan endpoint answers (`results/zai-api-observations-coding-<date>.md`: the key, thinking disabled, effort, clear_thinking, cache, stream) and the gate before the B block: do the two model names answer differently (`results/zai-distinguish-coding-<date>.md`) |
| `stack/count.sh` | the COUNTED runs of tier 1 on the hosted models (`guard`, `h`, `b`, `bmax`, `summary`), only after the freeze: it restarts the gateway, checks the freeze manifest (`harness/arch_freeze.py check --wsl`), the gateway's copies and the price list, prints its start and end in UTC, and stops the whole batch on any quota answer; after the H block (and again after B) it stops at a USAGE GATE: `harness/count_report.py` prints how many model calls the segment sent, the owner looks at the plan's usage page, and only `count.sh ack h` lets `b` start (`ack b` for `bmax`) |
| `results/pilot-report-20261203.md` | the pilot's report (45 runs: H 24, B 18, bmax 3), with `pilot-summary-20261203.txt` (the per-run and per-cell numbers) |
| `stack/start-llama.ps1`, `setup_keys.sh` | the local model's server (Windows side) and the z.ai key of the two hosted models (typed by the owner into a hidden prompt) |
| `personas/` | `p_short.md` (the short persona), `a1_note.md`, `a2_note.md`; `prep` composes `A0.md`..`A3.md` from them and the tag's own persona |
| `harness/arch_run.py` | the runner: saves raw observations |
| `harness/arch_checks.py` | every check and the key outcomes, computed from the raw records (design 5) |
| `harness/arch_analyze.py` | the analysis and its rules (design 9, 10) |
| `harness/arch_static.py` | what each architecture is made of: lines, tools, guard groups, persona bytes |
| `criteria/` | the pre-registered criteria, with the checksums of what is frozen |
| `results/` | pilot and counted runs, the price snapshot, the reports |

## The code

The code is `thesis-2026-12` (a0f2593) plus the overlay. The overlay is eight files: `container/agent-runner/src/arch.ts` and `prefetch.ts` (new), `pi-runner.ts` (reads the architecture; with no `TAI_ARCH` and no `/workspace/global/ARCH` it is what it was), `src/container-runner.ts` (two more settings reach the container), the two writers (the wait for the model is configurable) and two unit-test files. The architecture is chosen by `groups/global/ARCH` and the persona text beside it, both in the read-only persona mount, so the orchestrator needs no restart to change it.

## Running it

```
bash stack/arch_stack.sh prep && bash stack/arch_stack.sh build && bash stack/arch_stack.sh images all
bash stack/arch_stack.sh mocks && bash stack/arch_stack.sh gateway && bash stack/arch_stack.sh model mock
python3 harness/arch_run.py run --tag plumb --pilot --models mock        # the plumbing pass: no model is paid for
bash stack/setup_keys.sh                                                  # the owner types the z.ai key; then: bash stack/pilot.sh evidence | probe | h | distinguish | b | bmax | protocol | report
python3 harness/arch_analyze.py results/arch-pilot.jsonl --tag pilot --prices ~/tai-arch/prices.json
python3 harness/arch_freeze.py write --wsl                                # the freeze (design 8.4): sha256 of everything frozen, into criteria/freeze-manifest.json
bash stack/count.sh h && bash stack/count.sh b                            # the counted runs of tier 1 on the hosted models, one at a time; --resume after a halt
```

The nothing-counted pilot is for finding problems only (design 8.5). Counted runs start only after the criteria, the checks and the analysis are frozen with their checksums (design 8.4); `count.sh` refuses to start without a manifest that still matches.
