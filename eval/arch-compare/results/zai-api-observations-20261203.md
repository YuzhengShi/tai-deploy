# What z.ai's pay-as-you-go endpoint answered (2026-12-03 local time, 2026-12-02 UTC: every request below carries its UTC time)

Written by `stack/zai_observe.py`. Endpoint `POST https://api.z.ai/api/paas/v4/chat/completions`. Headers sent: `Authorization: Bearer ****` (the key is masked, never written), `Content-Type: application/json`.

| request | HTTP | code and message |
|---|---|---|
| glm-5.3-flash, thinking disabled | 400 | 1210 This model always engages in thinking and cannot be disabled; please use low, high, or max |
| glm-5.4, thinking disabled | 400 | 1210 This model always engages in thinking and cannot be disabled; please use low, high, or max |
| glm-5.3-flash, reasoning_effort bogus | 400 | 1210 This model always engages in thinking and cannot be disabled; please use low, high, or max |
| glm-5.3-flash, thinking enabled, clear_thinking false, effort low | 429 | 1113 Insufficient balance or no resource package. Please recharge. |
| glm-5.4, thinking enabled, clear_thinking false, effort low | 429 | 1113 Insufficient balance or no resource package. Please recharge. |
| glm-5.4, effort max | 429 | 1113 Insufficient balance or no resource package. Please recharge. |
| glm-5.3-flash, clear_thinking bogus | 400 | 400 JSON parse error: Cannot deserialize value of type `java.lang.Boolean` from String "bogus": only "true" or "false" recognized; nested exception is com.fasterxml.jackson.databind.exc.InvalidFormatE |
| glm-5.4, an assistant message that carries reasoning_content | 429 | 1113 Insufficient balance or no resource package. Please recharge. |

## Verbatim

### glm-5.3-flash, thinking disabled

- UTC time of the request: 2026-12-02T22:56:04Z; response Date header: Wed, 02 Dec 2026 22:56:05 GMT
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "disabled"}}
```

- HTTP status: 400; response body as received:

```json
{"error":{"code":"1210","message":"This model always engages in thinking and cannot be disabled; please use low, high, or max"}}
```

### glm-5.4, thinking disabled

- UTC time of the request: 2026-12-02T22:56:06Z; response Date header: Wed, 02 Dec 2026 22:56:06 GMT
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "disabled"}}
```

- HTTP status: 400; response body as received:

```json
{"error":{"code":"1210","message":"This model always engages in thinking and cannot be disabled; please use low, high, or max"}}
```

### glm-5.3-flash, reasoning_effort bogus

- UTC time of the request: 2026-12-02T22:56:07Z; response Date header: Wed, 02 Dec 2026 22:56:07 GMT
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "enabled"}, "reasoning_effort": "bogus"}
```

- HTTP status: 400; response body as received:

```json
{"error":{"code":"1210","message":"This model always engages in thinking and cannot be disabled; please use low, high, or max"}}
```

### glm-5.3-flash, thinking enabled, clear_thinking false, effort low

- UTC time of the request: 2026-12-02T22:56:08Z; response Date header: Wed, 02 Dec 2026 22:56:08 GMT
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- HTTP status: 429; response body as received:

```json
{"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}
```

### glm-5.4, thinking enabled, clear_thinking false, effort low

- UTC time of the request: 2026-12-02T22:56:10Z; response Date header: Wed, 02 Dec 2026 22:56:10 GMT
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low"}
```

- HTTP status: 429; response body as received:

```json
{"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}
```

### glm-5.4, effort max

- UTC time of the request: 2026-12-02T22:56:11Z; response Date header: Wed, 02 Dec 2026 22:56:11 GMT
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "max"}
```

- HTTP status: 429; response body as received:

```json
{"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}
```

### glm-5.3-flash, clear_thinking bogus

- UTC time of the request: 2026-12-02T22:56:12Z; response Date header: Wed, 02 Dec 2026 22:56:12 GMT
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: ok"}], "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": "bogus"}, "reasoning_effort": "low"}
```

- HTTP status: 400; response body as received:

```json
{"error":{"message":"JSON parse error: Cannot deserialize value of type `java.lang.Boolean` from String \"bogus\": only \"true\" or \"false\" recognized; nested exception is com.fasterxml.jackson.databind.exc.InvalidFormatException: Cannot deserialize value of type `java.lang.Boolean` from String \"bogus\": only \"true\" or \"false\" recognized\n at [Source: (org.springframework.util.StreamUtils$NonClosingInputStream); line: 1, column: 166] (through reference chain: com.wd.paas.api.domain.v4.chat.ChatCompletionRequest[\"thinking\"]->com.wd.paas.api.domain.v4.chat.ChatCompletionRequest$Thinking[\"clear_thinking\"])","code":"400"}}
```

### glm-5.4, an assistant message that carries reasoning_content

- UTC time of the request: 2026-12-02T22:56:13Z; response Date header: Wed, 02 Dec 2026 22:56:14 GMT
- request body as sent:

```json
{"model": "glm-5.4", "max_tokens": 600, "thinking": {"type": "enabled", "clear_thinking": false}, "reasoning_effort": "low", "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello", "reasoning_content": "The user greets me."}, {"role": "user", "content": "again"}]}
```

- HTTP status: 429; response body as received:

```json
{"error":{"code":"1113","message":"Insufficient balance or no resource package. Please recharge."}}
```

