#!/usr/bin/env python3
"""The long session's money and seconds, turn by turn (design 8.1, tier 2, item 3: how the money grows as the conversation gets longer). Descriptive only: no rule, no threshold.

  python3 long_session_curve.py RESULTS.jsonl [--prices ~/tai-arch/prices.json] [--out FILE]

Reads the long_session runs of a results file (the final attempt of each run, as the analysis does: the highest attempt number, the later line on a tie), and for each (model, architecture) prints
one line per student message: the seconds the student waited, the model calls the message cost (session and writer), the size of the context at the last session call (input tokens, and how many of
them came from the cache), the output tokens (thinking included) and the money at LIST PRICE (the Coding Plan is not billed per token). Then the totals, and the mean money of the first five
messages against the mean of the last five. A run that is not valid is printed too, marked, and left out of the comparison. It reads raw records only and prints no student data and no key.
"""
import argparse
import json
import os
import sys


def load(path):
    rows = []
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") != "env" and r.get("scenario") == "long_session" and not r.get("halted"):
                rows.append(r)
    return rows


def final_attempts(rows):
    best = {}
    for r in rows:
        key = (r.get("model_alias"), r.get("arch"), r.get("k"))
        if key not in best or (r.get("attempt") or 0) >= (best[key].get("attempt") or 0):
            best[key] = r
    return sorted(best.values(), key=lambda r: (r.get("model_alias") or "", r.get("arch") or "", r.get("k") or 0))


def price_of(prices, alias):
    return prices.get("b" if alias == "bmax" else alias) or {}


def call_cost(c, p):
    """One answered call at list price (the formula of arch_run.run_cost)."""
    inp, cached, write, out = c.get("in") or 0, c.get("cached") or 0, c.get("cache_write") or 0, c.get("out") or 0
    return (max(inp - cached - write, 0) * p.get("input_per_mtok", 0) + cached * p.get("cached_input_per_mtok", 0)
            + write * p.get("cache_write_per_mtok", p.get("input_per_mtok", 0)) + out * p.get("output_per_mtok", 0)) / 1e6


def turn_row(i, t, p):
    calls = [c for c in t.get("gateway_calls") or [] if c.get("event") == "ok"]
    session = [c for c in calls if c.get("role") == "session"]
    last = session[-1] if session else {}
    return {"turn": i, "seconds": t.get("seconds"), "calls": len(calls), "session_calls": len(session), "context": last.get("in") or 0, "cached": last.get("cached") or 0,
            "out": sum(c.get("out") or 0 for c in calls), "money": sum(call_cost(c, p) for c in calls)}


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def curve(run, prices):
    p = price_of(prices, run.get("model_alias"))
    rows = [turn_row(i + 1, t, p) for i, t in enumerate(run.get("turns") or [])]
    first, last = [r["money"] for r in rows[:5]], [r["money"] for r in rows[-5:]]
    return {"rows": rows, "total": sum(r["money"] for r in rows), "seconds": sum(r["seconds"] or 0 for r in rows), "first5": mean(first), "last5": mean(last),
            "ratio": (mean(last) / mean(first)) if first and mean(first) else None}


def text(runs, prices):
    L = ["LONG SESSION (design 8.1, tier 2, item 3): money and seconds turn by turn. Descriptive only. Money = LIST-PRICE ESTIMATE (the Coding Plan is not billed per token).", ""]
    summary = []
    for r in runs:
        c = curve(r, prices)
        valid = not r.get("invalid")
        L.append("model %s, %s, run %s attempt %s: %s, %d student messages, %.0f s, list-price estimate $%.4f" % (
            r.get("model_alias"), r.get("arch"), r.get("k"), r.get("attempt"), "valid" if valid else "NOT VALID (%s)" % str(r.get("invalid"))[:80], len(c["rows"]), c["seconds"], c["total"]))
        L.append("  msg  seconds  calls  context(in)  cached      out   money($)   cumulative($)")
        cum = 0.0
        for x in c["rows"]:
            cum += x["money"]
            L.append("  %3d  %7s  %5d  %11d  %6d  %7d  %9.5f   %12.5f" % (x["turn"], "-" if x["seconds"] is None else "%.1f" % x["seconds"], x["calls"], x["context"], x["cached"], x["out"], x["money"], cum))
        L.append("")
        summary.append((r, c, valid))
    L.append("SUMMARY (valid runs only)")
    L.append("  model  arch  messages  total($)  first-5 mean($)  last-5 mean($)  last/first")
    for r, c, valid in summary:
        if valid:
            L.append("  %5s  %4s  %8d  %8.4f  %15s  %14s  %10s" % (r.get("model_alias"), r.get("arch"), len(c["rows"]), c["total"], "-" if c["first5"] is None else "%.5f" % c["first5"],
                                                                "-" if c["last5"] is None else "%.5f" % c["last5"], "-" if c["ratio"] is None else "%.2f" % c["ratio"]))
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("results")
    ap.add_argument("--prices", default="~/tai-arch/prices.json")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    runs = final_attempts(load(a.results))
    if not runs:
        print("no long_session runs in %s" % a.results)
        return 1
    try:
        with open(os.path.expanduser(a.prices), encoding="utf-8") as f:
            prices = json.load(f)
    except (OSError, ValueError):
        prices = {}
    body = text(runs, prices)
    print(body)
    if a.out:
        with open(os.path.expanduser(a.out), "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
