# Re-reading of the z.ai pages, 2026-12-03T02:34:22Z

Written by `stack/price_recheck.py` before the counted runs (criteria limitation 13). The pages are fetched as their .md text, in memory; only their sha256 and the two models' price rows are kept here.

| page | sha256 now | the snapshot's (prices-20261203.json) | same |
|---|---|---|---|
| https://docs.z.ai/guides/overview/pricing | `47d99134e4ff677af65c5a24cbf2f0d86f726ab7d25df098e9866269e3972c6f` | `47d99134e4ff677af65c5a24cbf2f0d86f726ab7d25df098e9866269e3972c6f` | yes |
| https://docs.z.ai/guides/capabilities/thinking | `18eb6da61ed960e896726bc9a8e4aef687fe524246fda18d6bec050bd8926b6e` | `18eb6da61ed960e896726bc9a8e4aef687fe524246fda18d6bec050bd8926b6e` | yes |
| https://docs.z.ai/guides/capabilities/thinking-mode | `9074c67aedd1294ba3baa2badbd8b4742776fbc6c7d2bd1508f7bb27c959dd9b` | `9074c67aedd1294ba3baa2badbd8b4742776fbc6c7d2bd1508f7bb27c959dd9b` | yes |
| https://docs.z.ai/api-reference/api-code | `863aaf0d8a7b3309e71056a5ea786a2c889d985fb65a607459a12771291446f5` | `863aaf0d8a7b3309e71056a5ea786a2c889d985fb65a607459a12771291446f5` | yes |

## Prices (USD per million tokens) read from the pricing page, against the snapshot

- h (GLM-5.3-Flash): table rows: GLM-5.3-Flash | \$0.15 | \$0.03 | Limited-time Free | \$0.50
  snapshot input 0.15 / cached 0.03 / output 0.50; page input 0.15 / cached 0.03 / output 0.5: the same
- b (GLM-5.4): table rows: GLM-5.4 | \$1.4 | \$0.26 | Limited-time Free | \$4.4
  snapshot input 1.40 / cached 0.26 / output 4.40; page input 1.4 / cached 0.26 / output 4.4: the same

**Verdict: the prices and the pages are as in the snapshot**
