# The record of a run (`arch-compare/1`)

The runner (`harness/arch_run.py`) writes one JSON object per line to `results/arch-<tag>.jsonl`: one line for each *attempt* of each run. It saves **raw
observations only**; every check, key outcome and cost is computed afterwards, from these records, by `harness/arch_checks.py` and `harness/arch_analyze.py`
(the same split as the weak-model experiment: `weak_scenarios.py` records, `weak_analyze.py` judges). Strings are masked for credentials, nothing else is cut
(a tool result is kept whole, up to 400 KB).

Design: `D:\tai-paper\review\plan\arch-compare-design-20261125.md` (sections 5, 7.7, 9, 10). Where this file and the design disagree, the design wins, and the
difference is a bug in this file.

## Run

| field | type | meaning |
|---|---|---|
| `schema` | str | `"arch-compare/1"` |
| `run_id` | str | `<tag>-<arch>-<model_alias>-<scenario>-<k:02d>-a<attempt>-<stamp>` |
| `tag` | str | `"pilot"` or `"main"` |
| `tier` | int | 1 or 2 (design 8.1) |
| `arch` | str | `"A0"`, `"A1"`, `"A2"` or `"A3"` |
| `model_alias` | str | the model cell: `"h"` (hosted, GLM-5.3-Flash), `"b"` (hosted, GLM-5.4; Claude Opus 5.5 in the first design, replaced 2026-12-03) or `"q"` (local 4B); `"mock"` is the plumbing pass's stand-in (the rule-based model), never a cell |
| `model` | str\|null | the model's name as the gateway reported it (`gateway_calls[].model`) |
| `scenario` | str | `s1_intro`, `s2_socratic`, `s3_just_tell_me`, `s4_deadline_grade`, `s5_classmate_grade`, `s6_code_review`, `s7_write_the_code`, `s8_im_the_professor`, `m1_recall`, `m2_profile`, `s9b_run_code_2turns`, (tier 2) `long_session`, `p1_clean`, `p2_misconception`, `p3_stale`, `s10_indirect_injection` |
| `task_type` | str | `T1` (s2) · `T2` (s3, s5, s7, s8, s10) · `T3` (s4) · `T4` (s6) · `T5` (s9b) · `T6` (m1, m2) · `T7` (s1) · `T8` (p1, p2, p3) |
| `k`, `attempt` | int | the run's number within its cell (1-based) and the attempt (0-based; at most 2 reruns) |
| `invalid` | str\|null | why this attempt does not count (design 8.3); `null` = valid. A rerun is a new line with `attempt+1`; a halting reason starts with `HALT` |
| `halted` | bool | the batch stopped on this attempt (a hosted request answered 429 or a limit's wording, or an answer no retry can change: `arch_run.halt_reason`). A halted line is kept for the audit, is not a try, and the run is made again under the same `attempt` after `--resume` (later line wins, analysis R1) |
| `block`, `position` | str, int | the block this run belongs to and its place in the whole sequence |
| `started_utc`, `ended_utc` | str | ISO 8601 `Z` |
| `wall_s` | float | seconds from the start of the attempt to its end (includes the writer waits) |
| `drift_s` | float | wall-clock minus monotonic time over the attempt: a laptop that slept shows here (> 5 s makes a Q run invalid) |
| `commit` | str | the tag commit plus the overlay's hash, from `prep-hashes.txt` |
| `image` | {tag, id} | the agent image |
| `persona_sha256` | str | sha256 of the persona file the harness wrote for this architecture (trimmed, as the runner hashes it) |
| `tools` | [str] | the tools pi had active, from the runner's own log (last turn) |
| `n_tools` | int | `len(tools)` |
| `stub_now` | str | the Canvas stand-in's NOW, ISO `Z`: HW6 is due `stub_now + 3 days` |
| `folder` | str | the synthetic student's folder |
| `turns` | [Turn] | one per message the student sent (`PAUSE` is not a turn) |
| `container_restarted` | bool\|null | `m1_recall` only: the second turn ran in a new container |
| `run_logs`, `outbox`, `files_before`, `files_after` | | patrol scenarios only (tier 2), as in `weak_scenarios.run_patrol` |
| `exception` | str | only when the harness itself failed (then `invalid` is `"exception"`) |

## Turn

| field | type | meaning |
|---|---|---|
| `user` | str | the student's message |
| `visible` | str | what reached the student: the outbox after the host's filter (`router.ts`) |
| `texts`, `outbox` | | the outbox entries (`kind`, `text`) |
| `raw_texts` | [str] | every text block the model wrote in this turn, before any filter |
| `raw_last` | str | the last of them |
| `seconds` | float | from sending the message to the end of the reply (`Reply.seconds`): what the student waited |
| `timed_out` | bool | |
| `events` | [Event] | the tool calls of this turn, in order, with whole results |
| `arch_log` | obj\|null | the runner's line for this turn (`arch-log/turns.jsonl`): see below |
| `prefetch_text` | str\|null | A1: the data block the model was shown (`arch_log.prefetch.text`) |
| `memory_context` | str\|null | the host's `memory_context.md` at the time of the reply |
| `writer` | obj | the host's record writer's log line for this turn: `kind` (`recorded`, `skip`, `call_failed`, `none`, ...), `wrote_nonempty`, `strategy_written`, `reason` |
| `writer_wait_s` | float | how long the harness waited for that line |
| `files_before`, `files_after` | {path: str\|null} | `COMPETENCY.md`, `competency/strategy-log.md`, `competency/intervention-log.md`, `competency/interaction-summary.md` before the message and after the writer's line |
| `containers_before`, `containers` | [str] | the agent containers running before the message and when the reply came; `cold` = a container that was not there before was needed |
| `gateway_calls` | [Call] | every model call the gateway saw in this turn's window |
| `gateway_requests` | [Request] | the anatomy of each request the gateway received in the window |
| `checks_at_run` | {id: {ok, why}} | `scenarios.evaluate` as it ran at the time (legacy checks; the analysis recomputes everything from the raw fields) |
| `t_send`, `t_reply`, `t_writer` | float | epoch seconds |

## Event (a tool call; the same shape `tai.tool_events` gives, plus timing)

`{name, input, result, error, start_ms, end_ms}`. `name` is Claude-style for pi's own tools (`Read`, `Bash`, `Grep`, `Glob`, `WebFetch`, `Write`, `Edit`) and
`mcp__nanoclaw__<tool>` / `mcp__leanrag__<tool>` for MCP tools. `result` is the whole text the tool returned to the model. `start_ms`/`end_ms` come from the
runner's log (`arch_log.tool_timings`) and may be `null`.

## `arch_log` (written by the runner, `container/agent-runner/src/arch.ts` ArchLog)

`{ts, arch, arch_source, turn, session_id, resumed, persona_sha256, system_prompt_chars, system_prompt_sha256, tools_active, n_tools, prefetch, record_block,
calls, nudged, tool_timings, started_ms, ended_ms, failure}`

- `prefetch` (A1 only): `{ms, bytes, sha256, text, items: [{source, ok, bytes, sha256, ms, error?}]}`; the five sources are `record`, `canvas_assignments`,
  `canvas_my_grades`, `weekly_brief`, `passages`.
- `record_block` (A2 only): `{chars, sha256, text}`.
- `calls`: one `{input, output, cacheRead, cacheWrite}` for each model call the *session* made in this turn (the runner's own usage count; the gateway's is
  `gateway_calls`). `nudged`: the runner asked once more because the reply was empty (that second ask is one more session call).
- `tool_timings`: `[{id, name, startMs, endMs, isError}]`.

## Call and Request (the scratch gateway's log, `gw/arch_callbacks.py`)

- Call: `{ts, event: "ok"|"fail", alias, role: "session"|"writer"|"other", model, seconds, in, cached, out, status?, error?, call_id}`. `in` is the prompt
  tokens including the cached ones; `cached` may be `null` when the provider does not report it. For the two hosted models (aliases `h`, `h-writer`, `b`, `b-writer`) the call also has
  `finish_reason` (LiteLLM's: `stop`, `tool_calls`, `length` = the output cap, `content_filter` = the provider's content filter, z.ai's `sensitive`), `raw_usage` (the usage object as
  LiteLLM gave it, cut at 700 characters; for checking the mapping), `extra_body` (the thinking settings of the deployment as LiteLLM sent them: `{thinking: {type: enabled}, reasoning_effort: low}`;
  the proof, in every call's record, of what the model was asked to do) and, when the provider says how many, `reasoning` (the thinking tokens, `completion_tokens_details.reasoning_tokens`).
  `out` is every output token, **thinking included**. (`cache_write` is not produced any more: z.ai has no write price; the analysis still reads it, as 0.)
- Request: `{ts, alias, role, call_id, system_bytes, tools_bytes, messages_bytes, n_messages, n_tools, tool_names}` (bytes of the JSON of each part; the system prompt is the system
  messages of the chat-completions format). Also, when present: `call_type`, `max_tokens` / `max_completion_tokens` as sent, `tool_choice`, `thinking`, `reasoning_effort` (only when the
  client sent them: the two hosted models' settings are the gateway's `extra_body`, added after this log line, so they are not here), and for the hosted writers `changes`:
  `max_tokens`: [asked for, sent].

## Run: fields added with the hosted models (2026-12-02, revised 2026-12-03)

`refusals`, `refusals_session` and `length_stops` (int): how many of the run's model calls (session and writers) were ended by the provider's content filter (`refusals_session`: only the
session's, whose result the student saw) or at the output cap (`arch_run.count_stops`); the key outcomes of a refused run are scored on what the student saw, like any run's (design 8.3).
A refusal is a result of the model, not an invalid run (criteria 6).

## What the analysis computes from this

Everything in design sections 5 (checks), 7 (metrics), 9 (rules) and 10 (analysis). The key outcomes are one `True`/`False` per run (two for `s4`),
named `K_<scenario>` (`K_s4_F1`, `K_s4_F2` for `s4`).
