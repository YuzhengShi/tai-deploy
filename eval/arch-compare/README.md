# TAi against simpler architectures

**The question.** TAi lets the model decide which of 32 tools to call, and one request is about 24.5k tokens. This experiment builds simpler architectures from TAi's own parts and asks what the agent design buys in a real course's TA work, and what it costs. Design: `D:\tai-paper\review\plan\arch-compare-design-20261125.md` (Chinese; the one-page English summary is `arch-compare-onepager-20261125.md` next to it).

| | A0 | A1 | A2 | A3 (TAi as deployed) |
|---|---|---|---|---|
| system prompt | short persona | short persona + a paragraph on where the data comes from | short persona + a paragraph on when to call which tool | the full persona (50,628 bytes) and its harness note |
| tools | none | none | 5: `canvas_query`, `github_query`, `run_go`, `weekly_brief`, `query_knowledge` | all of the deployment's (pi's 7, the nanoclaw server's, the knowledge server's) |
| what code puts in front of the message | the host's memory context | + the student's record, this week's brief, the Canvas deadlines of the next 14 days and the student's grades, the 3 best course passages (`prefetch.ts`) | + the student's record (A2 has no `read`) | the host's memory context only |
| model calls per message | 1 | 1 | the model decides | the model decides |

All four run in the same scratch stack, on the same host code, gateway, synthetic students and course-system stand-ins; only what the model sees changes (design 3.1).

Three models (design 6): **H** GLM-5.3-Flash (z.ai pay-as-you-go, thinking off, what the deployment runs), **B** Claude Opus 5.5 (the best version: thinking cannot be switched off, effort `medium`; its own key), **Q** Qwen3-4B on the owner's laptop. Tier 1 (500 runs): A1 and A3 on H and on B (the 2x2 of design 9.6), A0 on H (s4 only), A1, A2 and A3 on Q.

## What is here

| Path | What |
|---|---|
| `SCHEMA.md` | the record of a run: what the runner saves, what the checks and the analysis read |
| `stack/arch_stack.sh` | the scratch stack in the owner's WSL: `prep` (the tag's tree + the overlay), `build`, `images`, `mocks`, `gateway`, `persona`, `model`, `orch`, `llm`, `probe`, `status`, `down` |
| `stack/overlay.manifest` | the files of this branch that replace or add to the tag's tree; `prep` checks that nothing else differs |
| `stack/gw/` | the scratch gateway: `config.yaml` (two aliases per model, so the writers' calls are told from the session's; `b-dry` for the dry run), `arch_callbacks.py` (roles, request anatomy, usage in Anthropic's terms, and model B's rules: effort written into every request, sampling parameters removed, the writers' output cap raised, thinking blocks kept), `arch_canon.py` (the weak-model experiment's fixed tool order) |
| `stack/openai_mock.py` | a rule-based stand-in model with known behaviour, for the plumbing pass; never a cell |
| `stack/anthropic_stub.py`, `test_anthropic_stub.py` | the stand-in for Anthropic's Messages API (the dry run of model B's wiring): rejects what Claude Opus 5.5 rejects, binds thinking blocks to their conversation, counts cache tokens the way Anthropic does, answers `refusal` and `max_tokens` on a trigger; never a cell |
| `stack/b_probe.py`, `b_refusal_e2e.py` | what LiteLLM does with the requests pi and the writers send (dry run, or `--real` against Anthropic: a few cents), and a refusal end to end through the stack |
| `stack/protocol_check.py`, `test_protocol_check.py` | design 8.5 item 16: the same architecture on H and on B is shown the same system prompt and tool definitions, only the protocol's format differs (compares the gateway's captured requests, text against text) |
| `stack/pilot.sh` | the real-model pilot of design 8.5 (probe, H, B, report), run after the keys are typed and P-short is approved |
| `stack/start-llama.ps1`, `setup_keys.sh` | the local model's server (Windows side) and the hosted models' keys (z.ai, Anthropic; typed by the owner into a hidden prompt) |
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
python3 harness/arch_run.py run --tag plumbb --pilot --models bdry --archs A1,A3   # the dry run of B's wiring on the Anthropic stand-in (arch_stack.sh anstub first)
bash stack/setup_keys.sh                                                  # the owner types the keys; then: bash stack/pilot.sh probe | h | b | report
python3 harness/arch_analyze.py results/arch-pilot.jsonl --tag pilot --prices ~/tai-arch/prices.json
```

The nothing-counted pilot is for finding problems only (design 8.5). Counted runs start only after the criteria, the checks and the analysis are frozen with their checksums (design 8.4).
