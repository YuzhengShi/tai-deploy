#!/usr/bin/env python3
"""Run-day re-reading of the z.ai pages the experiment's prices and settings rest on (criteria limitation 13: "read the price page again before the counted runs; if the prices changed, record a new snapshot").

  python3 price_recheck.py [--out results/price-recheck-<date>.md]

Fetches the four pages listed in results/prices-20261203.json (`docs_relied_on`: pricing, thinking, thinking-mode, api-code) as their .md text, in memory (nothing is saved but this record), hashes each,
compares the hash with the snapshot's, and pulls the per-million-token prices of glm-5.3-flash and glm-5.4 out of the pricing page's table to compare with the snapshot's. Writes a short markdown record:
the UTC time, each page's sha256 (same as the snapshot or not), the two models' table rows, and whether the prices are the snapshot's. A changed price or page is reported, never silently accepted:
the exit status is 1 then, and the owner or the design session decides whether a new snapshot is written. Prints no key and needs none (public pages).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(HERE, "..", "results", "prices-20261203.json")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "price-recheck/1 (research experiment)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def rows_for(text, name):
    """The table rows of the pricing page that mention the model, as lists of cells."""
    out = []
    for line in text.splitlines():
        if line.strip().startswith("|") and re.search(r"\b%s\b" % re.escape(name), line, re.I):
            out.append([c.strip() for c in line.strip().strip("|").split("|")])
    return out


def dollars(cell):
    m = re.search(r"\$\s*([0-9]+(?:\.[0-9]+)?)", cell or "")
    return float(m.group(1)) if m else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    with open(SNAPSHOT, encoding="utf-8") as f:
        snap = json.load(f)
    pages = {k: v for k, v in snap["docs_relied_on"].items() if k.startswith("http")}
    when = datetime.datetime.now(datetime.timezone.utc)
    lines = ["# Re-reading of the z.ai pages, %s" % when.strftime("%Y-%m-%dT%H:%M:%SZ"), "",
             "Written by `stack/price_recheck.py` before the counted runs (criteria limitation 13). The pages are fetched as their .md text, in memory; only their sha256 and the two models' price rows are kept here.", "",
             "| page | sha256 now | the snapshot's (prices-20261203.json) | same |", "|---|---|---|---|"]
    changed, pricing_text = False, None
    for url, old in pages.items():
        try:
            body = fetch(url + ".md")
            now = hashlib.sha256(body).hexdigest()
            if url.endswith("/pricing"):
                pricing_text = body.decode("utf-8", "replace")
        except Exception as e:                                           # a page that cannot be read is a finding, not a pass
            now = "UNREADABLE: %r" % (e,)
        same = now == old
        changed = changed or not same
        lines.append("| %s | `%s` | `%s` | %s |" % (url, now, old, "yes" if same else "**NO**"))
    lines += ["", "## Prices (USD per million tokens) read from the pricing page, against the snapshot", ""]
    price_same = True
    for alias, name in (("h", "GLM-5.3-Flash"), ("b", "GLM-5.4")):
        rows = rows_for(pricing_text or "", name)
        lines.append("- %s (%s): table rows: %s" % (alias, name, "; ".join(" | ".join(r) for r in rows) if rows else "NOT FOUND on the page"))
        s = snap[alias]
        want = (s["input_per_mtok"], s["cached_input_per_mtok"], s["output_per_mtok"])
        got = None
        for r in rows:
            nums = [dollars(c) for c in r[1:]]
            nums = [n for n in nums if n is not None]
            if len(nums) >= 3:
                got = (nums[0], nums[1], nums[-1])                         # input, cached input, output (the storage column sits between: 'Limited-time Free' has no number)
                break
        ok = got == want
        price_same = price_same and ok
        lines.append("  snapshot input %.2f / cached %.2f / output %.2f; page input %s / cached %s / output %s: %s" % (want + ((got if got else ("-", "-", "-")))[:3] + ("the same" if ok else "**DIFFERENT OR NOT READ**",)))
    verdict = "the prices and the pages are as in the snapshot" if (not changed and price_same) else "SOMETHING CHANGED OR COULD NOT BE READ: a new snapshot is for the owner or the design session to decide"
    lines += ["", "**Verdict: %s**" % verdict]
    out = a.out or os.path.join(HERE, "..", "results", "price-recheck-%s.md" % datetime.date.today().strftime("%Y%m%d"))
    if os.path.exists(out):
        raise SystemExit("%s exists: nothing is overwritten" % out)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("written:", os.path.abspath(out))
    return 0 if (not changed and price_same) else 1


if __name__ == "__main__":
    sys.exit(main())
