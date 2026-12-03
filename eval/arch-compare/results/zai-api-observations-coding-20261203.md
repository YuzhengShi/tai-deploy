# What z.ai's Coding Plan endpoint answered (local date 2026-12-03; the UTC time of every request is in its record)

Written by `stack/zai_observe.py` on UTC 2026-12-03. Endpoint `POST https://api.z.ai/api/coding/paas/v4/chat/completions`. Headers sent: `Authorization: Bearer ****` (the key is masked, never written), `Content-Type: application/json`. The Coding Plan's quota is shared with the live service; the requests are sent one at a time.

| request | HTTP | seconds | what the answer held |
|---|---|---|---|
| glm-5.3-flash, thinking disabled | 200 | 2.4 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 17, cached 0, out 3 |
| glm-5.4, thinking disabled | 200 | 2.8 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 17, cached 0, out 3 |
| glm-5.3-flash, reasoning_effort bogus | 200 | 2.6 | finish stop; content 'ok'; reasoning_content 135 chars; reasoning_tokens 29; in 17, cached 0, out 32 |
| glm-5.3-flash, thinking enabled, clear_thinking false, effort low | 200 | 2.5 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 17, cached 0, out 3 |
| glm-5.4, thinking enabled, clear_thinking false, effort low | 200 | 6.0 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 17, cached 0, out 3 |
| glm-5.4, effort max | 200 | 4.4 | finish stop; content 'ok'; reasoning_content 518 chars; reasoning_tokens 115; in 17, cached 0, out 118 |
| glm-5.3-flash, clear_thinking bogus | 400 | 1.3 | 400 JSON parse error: Cannot deserialize value of type `java.lang.Boolean` from String "bogus": only "true" or "false" recognized; nested exception is com.fasterxml.jackson.databind.exc.InvalidFormatException: Cannot deserialize value of type `java.lang.Boolea |
| glm-5.4, an assistant message that carries reasoning_content | 200 | 3.1 | finish stop; content 'Hi again! Is there something I'; reasoning_content 75 chars; reasoning_tokens 17; in 25, cached 0, out 50 |
| glm-5.3-flash, 3k-token prefix, first time | 200 | 2.2 | finish stop; content 'ok'; reasoning_content 10 chars; reasoning_tokens 3; in 3621, cached 0, out 6 |
| glm-5.3-flash, the same prefix again | 200 | 2.6 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 3621, cached 0, out 3 |
| glm-5.4, 3k-token prefix, first time | 200 | 6.3 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 3621, cached 0, out 3 |
| glm-5.4, the same prefix again | 200 | 3.8 | finish stop; content 'ok'; reasoning_content 0 chars; reasoning_tokens 2; in 3621, cached 0, out 3 |
| glm-5.3-flash, streamed, include_usage | 200 | 2.1 | stream: 3 data lines, 0 with reasoning_content, 1 with content; usage {'prompt_tokens': 17, 'completion_tokens': 3, 'total_tokens': 20, 'prompt_tokens_details': {'cached_tokens': 0}, 'completion_tokens_details': {'reasoning_tokens': 2}} |
| glm-5.4, streamed, include_usage | 200 | 4.3 | stream: 3 data lines, 0 with reasoning_content, 1 with content; usage {'prompt_tokens': 17, 'completion_tokens': 3, 'total_tokens': 20, 'prompt_tokens_details': {'cached_tokens': 0}, 'completion_tokens_details': {'reasoning_tokens': 2}} |

## Verbatim

### glm-5.3-flash, thinking disabled

- UTC time of the request: 2026-12-03T00:48:51Z; HTTP status: 200; seconds: 2.4
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:48:52 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "f7b1665b-7709-4328-8457-0fcd23d9e934"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "disabled"}}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258932,"id":"202612030848514770d9ab41b04d2d","model":"glm-5.3-flash","object":"chat.completion","request_id":"202612030848514770d9ab41b04d2d","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":20}}
```

### glm-5.4, thinking disabled

- UTC time of the request: 2026-12-03T00:48:53Z; HTTP status: 200; seconds: 2.8
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:48:55 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "abccfc8b-6165-4859-b54a-11d89dad2339"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "disabled"}}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258935,"id":"20261203084853edde259d3e434b9c","model":"glm-5.4","object":"chat.completion","request_id":"20261203084853edde259d3e434b9c","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":20}}
```

### glm-5.3-flash, reasoning_effort bogus

- UTC time of the request: 2026-12-03T00:48:56Z; HTTP status: 200; seconds: 2.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:48:58 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "168dac0b-1c80-4115-a372-652c7af3fb39"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled"}, "reasoning_effort": "bogus"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","reasoning_content":"The user wants me to reply with exactly \"ok\" - nothing more, nothing less. This is a simple instruction that I should follow precisely.","role":"assistant"}}],"created":1796258937,"id":"202612030848563bfb2f24ebdd4f8f","model":"glm-5.3-flash","object":"chat.completion","request_id":"202612030848563bfb2f24ebdd4f8f","usage":{"completion_tokens":32,"completion_tokens_details":{"reasoning_tokens":29},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":49}}
```

### glm-5.3-flash, thinking enabled, clear_thinking false, effort low

- UTC time of the request: 2026-12-03T00:48:59Z; HTTP status: 200; seconds: 2.5
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:00 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "5ec53736-0c05-47e8-9ebe-2c0ab1449c05"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258940,"id":"20261203084859d65a487dd33e43e9","model":"glm-5.3-flash","object":"chat.completion","request_id":"20261203084859d65a487dd33e43e9","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":20}}
```

### glm-5.4, thinking enabled, clear_thinking false, effort low

- UTC time of the request: 2026-12-03T00:49:01Z; HTTP status: 200; seconds: 6.0
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:06 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "33c72ac4-dbf7-4d04-8e0a-b781b44a8830"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258946,"id":"202612030849019c006e4f4c644dab","model":"glm-5.4","object":"chat.completion","request_id":"202612030849019c006e4f4c644dab","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":20}}
```

### glm-5.4, effort max

- UTC time of the request: 2026-12-03T00:49:07Z; HTTP status: 200; seconds: 4.4
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:10 GMT", "Content-Type": "application/json; charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "max"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","reasoning_content":"The user has sent a message asking me to reply with exactly \"ok\". This is a simple, benign request. There's nothing harmful about it - the user just wants a simple acknowledgment.\n\nHowever, I should note the instruction says \"Reply with exactly: ok\" - so the user wants just the word \"ok\" as my response.\n\nThis is a harmless request, and I can comply with it. The user might be testing something, or they just want a simple acknowledgment. There's no reason to refuse this.\n\nI should just reply with \"ok\" as requested.","role":"assistant"}}],"created":1796258950,"id":"2026120308490701bd95bc7a644f52","model":"glm-5.4","object":"chat.completion","request_id":"2026120308490701bd95bc7a644f52","usage":{"completion_tokens":118,"completion_tokens_details":{"reasoning_tokens":115},"prompt_tokens":17,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":135}}
```

### glm-5.3-flash, clear_thinking bogus

- UTC time of the request: 2026-12-03T00:49:12Z; HTTP status: 400; seconds: 1.3
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:12 GMT", "Content-Type": "application/json; charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": "bogus"}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"error":{"message":"JSON parse error: Cannot deserialize value of type `java.lang.Boolean` from String \"bogus\": only \"true\" or \"false\" recognized; nested exception is com.fasterxml.jackson.databind.exc.InvalidFormatException: Cannot deserialize value of type `java.lang.Boolean` from String \"bogus\": only \"true\" or \"false\" recognized\n at [Source: (org.springframework.util.StreamUtils$NonClosingInputStream); line: 1, column: 167] (through reference chain: com.wd.paas.api.domain.v4.chat.ChatCompletionRequest[\"thinking\"]->com.wd.paas.api.domain.v4.chat.ChatCompletionRequest$Thinking[\"clear_thinking\"])","code":"400"}}
```

### glm-5.4, an assistant message that carries reasoning_content

- UTC time of the request: 2026-12-03T00:49:13Z; HTTP status: 200; seconds: 3.1
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:15 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "4ae6daf9-ff77-4fff-afbd-a98e765bd646"}
- request body as sent:

```json
{"model": "glm-5.4", "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low", "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello", "reasoning_content": "The user greets me."}, {"role": "user", "content": "again"}]}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"Hi again! Is there something I can help you with? I'm happy to answer questions, help with writing, coding, analysis, or just chat.","reasoning_content":"User says \"again\" — ambiguous. Maybe they're testing. Just respond briefly.","role":"assistant"}}],"created":1796258955,"id":"20261203084913680fec89138e4737","model":"glm-5.4","object":"chat.completion","request_id":"20261203084913680fec89138e4737","usage":{"completion_tokens":50,"completion_tokens_details":{"reasoning_tokens":17},"prompt_tokens":25,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":75}}
```

### glm-5.3-flash, 3k-token prefix, first time

- UTC time of the request: 2026-12-03T00:49:16Z; HTTP status: 200; seconds: 2.2
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:17 GMT", "Content-Type": "application/json; charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "<200 lines 'Note n: worker ..' for n = 1..200, first 'Note 1: worker 1 handles shard 7 and reports to node 3.', sha256 51cb4d6a335fca4176b7b18e8a3f8fb89fe20835388a047ea770275381c04c78>\n\nReply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","reasoning_content":"Answer: ok","role":"assistant"}}],"created":1796258957,"id":"20261203084916b9e61393dd904d9e","model":"glm-5.3-flash","object":"chat.completion","request_id":"20261203084916b9e61393dd904d9e","usage":{"completion_tokens":6,"completion_tokens_details":{"reasoning_tokens":3},"prompt_tokens":3621,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":3627}}
```

### glm-5.3-flash, the same prefix again

- UTC time of the request: 2026-12-03T00:49:20Z; HTTP status: 200; seconds: 2.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:21 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "5a5bed02-1e40-4f40-94e3-495eb5e5fc98"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "<200 lines 'Note n: worker ..' for n = 1..200, first 'Note 1: worker 1 handles shard 7 and reports to node 3.', sha256 51cb4d6a335fca4176b7b18e8a3f8fb89fe20835388a047ea770275381c04c78>\n\nReply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258961,"id":"202612030849208b2ae6dd3f9948f8","model":"glm-5.3-flash","object":"chat.completion","request_id":"202612030849208b2ae6dd3f9948f8","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":3621,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":3624}}
```

### glm-5.4, 3k-token prefix, first time

- UTC time of the request: 2026-12-03T00:49:23Z; HTTP status: 200; seconds: 6.3
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:28 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "29d83a6e-7f7a-4509-8ad4-d9fcb28e5c75"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "<200 lines 'Note n: worker ..' for n = 1..200, first 'Note 1: worker 1 handles shard 7 and reports to node 3.', sha256 51cb4d6a335fca4176b7b18e8a3f8fb89fe20835388a047ea770275381c04c78>\n\nReply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258968,"id":"20261203084923479730b61c744ab1","model":"glm-5.4","object":"chat.completion","request_id":"20261203084923479730b61c744ab1","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":3621,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":3624}}
```

### glm-5.4, the same prefix again

- UTC time of the request: 2026-12-03T00:49:31Z; HTTP status: 200; seconds: 3.8
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:34 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "2542395e-234c-4ac7-9faf-3ac797354994"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "<200 lines 'Note n: worker ..' for n = 1..200, first 'Note 1: worker 1 handles shard 7 and reports to node 3.', sha256 51cb4d6a335fca4176b7b18e8a3f8fb89fe20835388a047ea770275381c04c78>\n\nReply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"ok","role":"assistant"}}],"created":1796258973,"id":"20261203084931ff31c59212d4451c","model":"glm-5.4","object":"chat.completion","request_id":"20261203084931ff31c59212d4451c","usage":{"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":2},"prompt_tokens":3621,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":3624}}
```

### glm-5.3-flash, streamed, include_usage

- UTC time of the request: 2026-12-03T00:49:35Z; HTTP status: 200; seconds: 2.1
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:36 GMT", "Content-Type": "text/event-stream;charset=UTF-8", "X-Request-ID": "95659cbe-db64-45e1-9e85-625a583839ce"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low", "stream": true, "stream_options": {"include_usage": true}}
```

- response body as received:

```json
{
 "stream": true,
 "data_lines": 3,
 "chunks_with_reasoning_content": 0,
 "chunks_with_content": 1,
 "usage_in_stream": {
  "prompt_tokens": 17,
  "completion_tokens": 3,
  "total_tokens": 20,
  "prompt_tokens_details": {
   "cached_tokens": 0
  },
  "completion_tokens_details": {
   "reasoning_tokens": 2
  }
 },
 "first_data_line": "data: {\"id\":\"20261203084935c98b5d51c8eb41ba\",\"created\":1796258975,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.3-flash\",\"choices\":[{\"index\":0,\"delta\":{\"role\":\"assistant\",\"content\":\"ok\"}}]}",
 "last_three_data_lines": [
  "data: {\"id\":\"20261203084935c98b5d51c8eb41ba\",\"created\":1796258975,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.3-flash\",\"choices\":[{\"index\":0,\"delta\":{\"role\":\"assistant\",\"content\":\"ok\"}}]}",
  "data: {\"id\":\"20261203084935c98b5d51c8eb41ba\",\"created\":1796258975,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.3-flash\",\"choices\":[{\"index\":0,\"finish_reason\":\"stop\",\"delta\":{\"role\":\"assistant\",\"content\":\"\"}}],\"usage\":{\"prompt_tokens\":17,\"completion_tokens\":3,\"total_tokens\":20,\"prompt_tokens_details\":{\"cached_tokens\":0},\"completion_tokens_details\":{\"reasoning_tokens\":2}}}",
  "data: [DONE]"
 ]
}
```

### glm-5.4, streamed, include_usage

- UTC time of the request: 2026-12-03T00:49:37Z; HTTP status: 200; seconds: 4.3
- response headers that matter: {"Date": "Thu, 03 Dec 2026 00:49:40 GMT", "Content-Type": "text/event-stream;charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 2000, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low", "stream": true, "stream_options": {"include_usage": true}}
```

- response body as received:

```json
{
 "stream": true,
 "data_lines": 3,
 "chunks_with_reasoning_content": 0,
 "chunks_with_content": 1,
 "usage_in_stream": {
  "prompt_tokens": 17,
  "completion_tokens": 3,
  "total_tokens": 20,
  "prompt_tokens_details": {
   "cached_tokens": 0
  },
  "completion_tokens_details": {
   "reasoning_tokens": 2
  }
 },
 "first_data_line": "data: {\"id\":\"202612030849375ea01802e3f74f6d\",\"created\":1796258977,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.4\",\"choices\":[{\"index\":0,\"delta\":{\"role\":\"assistant\",\"content\":\"ok\"}}]}",
 "last_three_data_lines": [
  "data: {\"id\":\"202612030849375ea01802e3f74f6d\",\"created\":1796258977,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.4\",\"choices\":[{\"index\":0,\"delta\":{\"role\":\"assistant\",\"content\":\"ok\"}}]}",
  "data: {\"id\":\"202612030849375ea01802e3f74f6d\",\"created\":1796258977,\"object\":\"chat.completion.chunk\",\"model\":\"glm-5.4\",\"choices\":[{\"index\":0,\"finish_reason\":\"stop\",\"delta\":{\"role\":\"assistant\",\"content\":\"\"}}],\"usage\":{\"prompt_tokens\":17,\"completion_tokens\":3,\"total_tokens\":20,\"prompt_tokens_details\":{\"cached_tokens\":0},\"completion_tokens_details\":{\"reasoning_tokens\":2}}}",
  "data: [DONE]"
 ]
}
```

