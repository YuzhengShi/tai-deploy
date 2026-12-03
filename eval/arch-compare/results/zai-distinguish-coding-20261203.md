# Do glm-5.3-flash and glm-5.4 answer differently at the Coding Plan endpoint? (local date 2026-12-03)

Written by `stack/zai_distinguish.py` on UTC 2026-12-03. Endpoint `POST https://api.z.ai/api/coding/paas/v4/chat/completions`, thinking disabled, temperature 0 and do_sample false, max_tokens 700, one request at a time. Headers sent: `Authorization: Bearer ****` (masked, never written).

**Verdict: DIFFERENT: no prompt got the same answer from both names** (exit status 0)

- clocks: identical no; common prefix 29 of 1172 / 1204 characters
- hashing: identical no; common prefix 68 of 1053 / 1075 characters
- go: identical no; common prefix 59 of 828 / 718 characters
- control (glm-5.3-flash, the first prompt twice): identical no; common prefix 6 of 1172 / 1200 characters
- control (glm-5.4, the first prompt twice): identical no; common prefix 29 of 1204 / 1255 characters

| request | HTTP | seconds | prompt / output tokens | answer (first 80 characters) |
|---|---|---|---|---|
| clocks, glm-5.3-flash | 200 | 5.1 | 32 / 205 | # Why Distributed Systems Can't Rely on Synchronized Clocks  Distributed systems |
| clocks, glm-5.4 | 200 | 9.6 | 32 / 201 | # Why Distributed Systems Cannot Rely on Synchronized Clocks  Distributed system |
| hashing, glm-5.3-flash | 200 | 4.6 | 31 / 231 | # Consistent Hashing vs. Modulo Hashing  **Modulo hashing** assigns a key to `ha |
| hashing, glm-5.4 | 200 | 6.6 | 31 / 228 | # Consistent Hashing vs. Modulo Hashing  **Modulo hashing** assigns keys using ` |
| go, glm-5.3-flash | 200 | 4.5 | 41 / 200 | ```go package main  import ( 	"bufio" 	"fmt" 	"os" )  func main() { 	seen := mak |
| go, glm-5.4 | 200 | 7.9 | 41 / 184 | ```go package main  import ( 	"bufio" 	"fmt" 	"os" )  func countDistinctLines()  |
| control: clocks again, glm-5.3-flash | 200 | 4.8 | 32 / 203 | # Why Synchronized Clocks Can't Order Events in Distributed Systems  Distributed |
| control: clocks again, glm-5.4 | 200 | 8.6 | 32 / 244 | # Why Distributed Systems Can't Rely on Synchronized Clocks  Distributed systems |

## Verbatim

### clocks, glm-5.3-flash

- UTC time of the request: 2026-12-03T01:20:03Z; HTTP status: 200; seconds: 5.1
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:07 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "f32c3bb0-4ff0-47b3-b4a2-15b9122856b6"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Explain in about 150 words why a distributed system cannot rely on synchronized clocks to order events."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Why Distributed Systems Can't Rely on Synchronized Clocks\n\nDistributed systems span multiple machines, each with its own physical clock, and these clocks inevitably drift apart due to slight differences in crystal oscillation rates and temperature variations. Even with protocols like NTP, synchronization is only approximate—clocks can only be coordinated within milliseconds at best, and network delays make perfect synchronization impossible.\n\nMore fundamentally, synchronization assumes messages travel instantaneously, but network latency is variable and unbounded. A timestamp assigned before a message is sent may appear *later* than the timestamp at the receiving machine, violating causality: an event that actually happened first could appear to have happened second.\n\nSince correctness often depends on knowing the true causal order of events (e.g., \"this update followed that read\"), physical timestamps cannot be trusted. Instead, systems use **logical clocks**, such as Lamport timestamps or vector clocks, which capture the happened-before relationship between events directly, ensuring consistent event ordering without requiring any notion of real time.","role":"assistant"}}],"created":1796260807,"id":"20261203092003330aa62a8dae4bb2","model":"glm-5.3-flash","object":"chat.completion","request_id":"20261203092003330aa62a8dae4bb2","usage":{"completion_tokens":205,"completion_tokens_details":{"reasoning_tokens":204},"prompt_tokens":32,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":237}}
```

### clocks, glm-5.4

- UTC time of the request: 2026-12-03T01:20:08Z; HTTP status: 200; seconds: 9.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:16 GMT", "Content-Type": "application/json; charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Explain in about 150 words why a distributed system cannot rely on synchronized clocks to order events."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Why Distributed Systems Cannot Rely on Synchronized Clocks\n\nDistributed systems cannot depend on synchronized physical clocks for ordering events because perfect synchronization is physically impossible. Clock drift is inevitable: quartz crystals in different machines tick at slightly different rates, causing clocks to diverge over time, even with synchronization protocols like NTP, which only bounds (never eliminates) error.\n\nThis uncertainty creates ambiguity. If two events occur on different machines within the clock skew window, comparing timestamps cannot reliably determine which happened first. Network delays make matters worse—clock synchronization messages themselves suffer variable latency, so machines cannot even agree on the correct time precisely.\n\nAdditionally, clocks can jump backward or forward due to adjustments, failures, or leap seconds, producing timestamps that violate causality (an effect appearing to precede its cause).\n\nConsequently, distributed systems rely on logical clocks (Lamport clocks, vector clocks) or consensus-based sequencing to capture causality, treating physical timestamps only as approximate metadata rather than authoritative ordering mechanisms.","role":"assistant"}}],"created":1796260816,"id":"20261203092008163843669e2e4d0e","model":"glm-5.4","object":"chat.completion","request_id":"20261203092008163843669e2e4d0e","usage":{"completion_tokens":201,"completion_tokens_details":{"reasoning_tokens":200},"prompt_tokens":32,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":233}}
```

### hashing, glm-5.3-flash

- UTC time of the request: 2026-12-03T01:20:18Z; HTTP status: 200; seconds: 4.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:21 GMT", "Content-Type": "application/json; charset=UTF-8"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "In about 150 words, compare consistent hashing with modulo hashing for sharding keys across servers."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Consistent Hashing vs. Modulo Hashing\n\n**Modulo hashing** assigns a key to `hash(key) % N` servers. It's simple and distributes keys uniformly, but changing N (adding/removing a server) reshuffles nearly all keys—when N changes, almost every key maps to a different server, causing massive cache misses or data migration.\n\n**Consistent hashing** maps both keys and servers onto a circular hash space (e.g., a 0–2³² ring), and each key belongs to the nearest server clockwise. When a server is added or removed, only the keys in its ring neighborhood remap—roughly 1/N of keys, not all of them. Virtual nodes (each physical server holding many ring positions) improve balance and smooth out load distribution.\n\n**Trade-offs:** Modulo hashing is faster, simpler, and fine for a fixed cluster. Consistent hashing adds complexity but enables elastic scaling with minimal disruption, which is why systems like Dynamo, Cassandra, and memcached clients use it. For dynamic clusters, consistent hashing is clearly superior; for static setups, modulo suffices.","role":"assistant"}}],"created":1796260821,"id":"20261203092018d3aa02b96e624957","model":"glm-5.3-flash","object":"chat.completion","request_id":"20261203092018d3aa02b96e624957","usage":{"completion_tokens":231,"completion_tokens_details":{"reasoning_tokens":230},"prompt_tokens":31,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":262}}
```

### hashing, glm-5.4

- UTC time of the request: 2026-12-03T01:20:22Z; HTTP status: 200; seconds: 6.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:28 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "3b013300-93c9-4ea6-8be0-d981c931044a"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "In about 150 words, compare consistent hashing with modulo hashing for sharding keys across servers."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Consistent Hashing vs. Modulo Hashing\n\n**Modulo hashing** assigns keys using `hash(key) % N`, where N is the number of servers. It's simple and distributes keys evenly, but it has a major flaw: when servers are added or removed, N changes, so nearly *every* key remaps to a different server. This triggers massive data redistribution across the cluster.\n\n**Consistent hashing** maps both servers and keys onto a circular hash ring (0 to 2³²). Each key is assigned to the first server found clockwise from its position on the ring. When a server joins or leaves, only the keys belonging to that server's adjacent arc need to move—roughly 1/N of the keys—while everything else stays put.\n\nConsistent hashing typically adds **virtual nodes** (multiple ring positions per server) to improve distribution balance, since naive placement can cause uneven loads.\n\n**Bottom line:** modulo hashing suits fixed clusters; consistent hashing is preferred for dynamic environments where elasticity and minimal data movement matter, such as distributed caches (e.g., Memcached, DynamoDB).","role":"assistant"}}],"created":1796260828,"id":"202612030920221cb3c4856df643cc","model":"glm-5.4","object":"chat.completion","request_id":"202612030920221cb3c4856df643cc","usage":{"completion_tokens":228,"completion_tokens_details":{"reasoning_tokens":227},"prompt_tokens":31,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":259}}
```

### go, glm-5.3-flash

- UTC time of the request: 2026-12-03T01:20:29Z; HTTP status: 200; seconds: 4.5
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:32 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "8f394e0a-3720-466c-9e6d-2a5e130d9df7"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Write a small Go function that reads lines from standard input and prints how many distinct lines it saw, then explain its memory use in two sentences."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"```go\npackage main\n\nimport (\n\t\"bufio\"\n\t\"fmt\"\n\t\"os\"\n)\n\nfunc main() {\n\tseen := make(map[string]struct{})\n\tscanner := bufio.NewScanner(os.Stdin)\n\n\tfor scanner.Scan() {\n\t\tseen[scanner.Text()] = struct{}{}\n\t}\n\tif err := scanner.Err(); err != nil {\n\t\tfmt.Fprintln(os.Stderr, \"error reading input:\", err)\n\t\tos.Exit(1)\n\t}\n\n\tfmt.Println(len(seen))\n}\n```\n\n**Memory use:** The map stores a copy of every distinct line, so memory grows in proportion to the total size of the unique input lines plus per-entry map overhead (keys, empty struct values, and hash bucket slack) — duplicates cost nothing extra since they only overwrite an existing key. `bufio.Scanner` allocates buffers up to the longest line encountered, but these are reused across iterations and don't grow with the number of lines, so they're negligible compared to the map.","role":"assistant"}}],"created":1796260832,"id":"20261203092029d6e6f3ad6a174de0","model":"glm-5.3-flash","object":"chat.completion","request_id":"20261203092029d6e6f3ad6a174de0","usage":{"completion_tokens":200,"completion_tokens_details":{"reasoning_tokens":199},"prompt_tokens":41,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":241}}
```

### go, glm-5.4

- UTC time of the request: 2026-12-03T01:20:34Z; HTTP status: 200; seconds: 7.9
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:40 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "3869ddf5-7bc6-406f-827b-6a81e62a1181"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Write a small Go function that reads lines from standard input and prints how many distinct lines it saw, then explain its memory use in two sentences."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"```go\npackage main\n\nimport (\n\t\"bufio\"\n\t\"fmt\"\n\t\"os\"\n)\n\nfunc countDistinctLines() {\n\tseen := make(map[string]struct{})\n\tsc := bufio.NewScanner(os.Stdin)\n\tfor sc.Scan() {\n\t\tseen[sc.Text()] = struct{}{}\n\t}\n\tif err := sc.Err(); err != nil {\n\t\tfmt.Fprintln(os.Stderr, \"error reading input:\", err)\n\t}\n\tfmt.Println(len(seen))\n}\n\nfunc main() {\n\tcountDistinctLines()\n}\n```\n\nMemory use: the map holds one copy of every distinct line plus map overhead (buckets, hash headers), so total memory grows linearly with the number of *unique* lines and their combined length. Duplicate lines cost nothing extra beyond the transient scanner buffer, though `bufio.Scanner` buffers one line at a time (up to 64 KB by default) while reading.","reasoning_content":"Simple answer.","role":"assistant"}}],"created":1796260840,"id":"20261203092033e1bee67ba81f4948","model":"glm-5.4","object":"chat.completion","request_id":"20261203092033e1bee67ba81f4948","usage":{"completion_tokens":184,"completion_tokens_details":{"reasoning_tokens":3},"prompt_tokens":41,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":225}}
```

### control: clocks again, glm-5.3-flash

- UTC time of the request: 2026-12-03T01:20:42Z; HTTP status: 200; seconds: 4.8
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:45 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "50476287-458c-455d-b948-6d37cf7b63f0"}
- request body as sent:

```json
{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "Explain in about 150 words why a distributed system cannot rely on synchronized clocks to order events."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Why Synchronized Clocks Can't Order Events in Distributed Systems\n\nDistributed systems cannot rely on synchronized clocks to establish event ordering because perfect clock synchronization is physically impossible. Clocks on different machines drift at slightly different rates due to variations in hardware crystals and temperature, and even with protocols like NTP, synchronization errors of milliseconds persist across networks.\n\nThis matters because events in distributed systems occur at microsecond timescales. Two events on different machines may happen so close together that clock skew exceeds the actual time gap between them, causing clocks to report the wrong order. Network delays also make it impossible to know exactly when a timestamp was assigned relative to other events.\n\nSince algorithms like replication and consistency depend on correctly ordering operations (e.g., determining which write happened \"last\"), incorrect ordering corrupts system state. Instead, systems use **logical clocks**—such as Lamport timestamps or vector clocks—which order events based on causal relationships (happened-before), guaranteeing consistent ordering regardless of physical time discrepancies.","role":"assistant"}}],"created":1796260845,"id":"202612030920415ae9ae9e441b4d65","model":"glm-5.3-flash","object":"chat.completion","request_id":"202612030920415ae9ae9e441b4d65","usage":{"completion_tokens":203,"completion_tokens_details":{"reasoning_tokens":202},"prompt_tokens":32,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":235}}
```

### control: clocks again, glm-5.4

- UTC time of the request: 2026-12-03T01:20:46Z; HTTP status: 200; seconds: 8.6
- response headers that matter: {"Date": "Thu, 03 Dec 2026 01:20:54 GMT", "Content-Type": "application/json; charset=UTF-8", "X-Request-ID": "ad625431-ce39-448f-95e9-d204daae26a5"}
- request body as sent:

```json
{"model": "glm-5.4", "messages": [{"role": "user", "content": "Explain in about 150 words why a distributed system cannot rely on synchronized clocks to order events."}], "max_tokens": 700, "thinking": {"type": "disabled"}, "temperature": 0, "do_sample": false}
```

- response body as received:

```json
{"choices":[{"finish_reason":"stop","index":0,"message":{"content":"# Why Distributed Systems Can't Rely on Synchronized Clocks\n\nDistributed systems cannot depend on synchronized clocks for event ordering for several fundamental reasons.\n\nFirst, **perfect synchronization is physically impossible**. Clock drift causes physical clocks to run at slightly different rates, and synchronization protocols like NTP only bound clock skew rather than eliminating it—offsets of milliseconds or more are common.\n\nSecond, **uncertainty is unavoidable**. Network delays are variable, so even reading a time server introduces unknown error. A process can never know exactly how far its clock deviates from others at any moment.\n\nThird, **causality can be violated**. If event A causes event B (say, a message send and its receive), but B's machine has a clock running behind A's, timestamps may wrongly show B happening \"before\" A. Such anomalies can corrupt ordering-dependent logic like distributed locks, database commits, or leader election.\n\nFinally, **clocks can jump**—NTP corrections or leap seconds can move time backward abruptly, breaking any timestamp-based invariants.\n\nConsequently, systems instead use logical clocks (Lamport clocks, vector clocks) or consensus protocols to establish causally consistent event ordering.","role":"assistant"}}],"created":1796260853,"id":"20261203092046332b82b0fc9547aa","model":"glm-5.4","object":"chat.completion","request_id":"20261203092046332b82b0fc9547aa","usage":{"completion_tokens":244,"completion_tokens_details":{"reasoning_tokens":243},"prompt_tokens":32,"prompt_tokens_details":{"cached_tokens":0},"total_tokens":276}}
```

