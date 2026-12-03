#!/usr/bin/env python3
"""The long session's money and seconds, turn by turn (design 8.1, tier 2, item 3: how the money grows as the conversation gets longer). Descriptive only: no rule, no threshold.

  python3 long_session_curve.py RESULTS.jsonl [--prices ~/tai-arch/prices.json] [--gateway ~/tai-arch/logs/gateway.jsonl] [--out FILE]

Reads the long_session runs of a results file (the final attempt of each run, as the analysis does: the highest attempt number, the later line on a tie), and for each (model, architecture) prints
one line per student message: the seconds the student waited (the records'), the model calls the message cost (session and writer), the size of the context at the last session call (input tokens, and how
many of them came from the cache), the output tokens (thinking included) and the money at LIST PRICE (the Coding Plan is not billed per token). Then the totals, and the mean money of the first five
messages against the mean of the last five. A run that is not valid is printed too, marked, and left out of the comparison. It reads raw records only and prints no student data and no key.

Without --gateway the calls of a turn are the records' (the calls whose rows fell into the turn's window). With --gateway the gateway's own log is the truth and every call is counted ONCE, in the turn it
belongs to (reconcile_calls.py: a writer call that began before the turn's first session call began belongs to the turn before; a call no record holds belongs to the turn in progress), and the queue
seconds of the turn (the local model has one slot) are given beside the seconds the student waited.
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reconcile_calls as rc  # noqa: E402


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
    return rc.cost_of(c, p)


def row_of(i, t, calls, p, queue=None, moved=None):
    ok = [c for c in calls if c.get("event") == "ok"]
    session = [c for c in ok if c.get("role") == "session"]
    last = session[-1] if session else {}
    row = {"turn": i, "seconds": t.get("seconds"), "calls": len(ok), "session_calls": len(session), "context": last.get("in") or 0, "cached": last.get("cached") or 0,
           "out": sum(c.get("out") or 0 for c in ok), "money": sum(call_cost(c, p) for c in ok)}
    if queue is not None:
        row["queue"] = queue
    if moved is not None:
        row["moved_in"], row["moved_out"] = moved
    return row


def turn_row(i, t, p):
    return row_of(i, t, t.get("gateway_calls") or [], p)


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def summarize(rows):
    first, last = [r["money"] for r in rows[:5]], [r["money"] for r in rows[-5:]]
    return {"rows": rows, "total": sum(r["money"] for r in rows), "seconds": sum(r["seconds"] or 0 for r in rows), "first5": mean(first), "last5": mean(last),
            "ratio": (mean(last) / mean(first)) if first and mean(first) else None}


def curve(run, prices):
    """The run's rows as the records hold them."""
    p = price_of(prices, run.get("model_alias"))
    return summarize([turn_row(i + 1, t, p) for i, t in enumerate(run.get("turns") or [])])


def corrected_curve(run, res, prices):
    """The run's rows with every call counted once, in the turn it belongs to (res: reconcile_calls.reconcile_alias of the run's alias; the run is one of res['runs'])."""
    p = price_of(prices, run.get("model_alias"))
    i = next((k for k, r in enumerate(res["runs"]) if r is run), None)
    if i is None:
        raise ValueError("the run is not one of the reconciliation's runs")
    by_turn = defaultdict(list)
    for cid, row in res["gateway"].items():
        if res["owner"].get(cid, (None,))[0] == i:
            by_turn[res["owner"][cid][1]].append(row)
    rows = []
    for ti, t in enumerate(run.get("turns") or []):
        calls = sorted(by_turn.get(ti, []), key=lambda c: c.get("ts") or 0)
        recorded = {c.get("call_id") for c in (t.get("gateway_calls") or []) if c.get("call_id")}
        owned = {c.get("call_id") for c in calls}
        rows.append(row_of(ti + 1, t, calls, p, queue=res["queue_by_turn"].get((i, ti), 0.0), moved=(len(owned - recorded), len([c for c in recorded if res["owner"].get(c) != (i, ti)]))))
    return summarize(rows)


def text(runs, prices, res_by_alias=None):
    corrected = bool(res_by_alias)
    L = ["LONG SESSION (design 8.1, tier 2, item 3): money and seconds turn by turn. Descriptive only. Money = LIST-PRICE ESTIMATE (the Coding Plan is not billed per token).",
         ("Calls: the gateway's own log, each call once, in the turn it belongs to (reconcile_calls.py); the queue is the seconds a call waited for the local model's one slot." if corrected
          else "Calls: as the records hold them (the rows that fell into the turn's window; reconcile_calls.py lists what that misses or counts twice)."), ""]
    summary = []
    for r in runs:
        res = (res_by_alias or {}).get(r.get("model_alias"))
        c = corrected_curve(r, res, prices) if res else curve(r, prices)
        valid = not r.get("invalid")
        L.append("model %s, %s, run %s attempt %s: %s, %d student messages, %.0f s, list-price estimate $%.4f" % (
            r.get("model_alias"), r.get("arch"), r.get("k"), r.get("attempt"), "valid" if valid else "NOT VALID (%s)" % str(r.get("invalid"))[:80], len(c["rows"]), c["seconds"], c["total"]))
        if res:
            L.append("  msg  seconds  queue  calls  context(in)  cached      out   money($)   cumulative($)   moved(in/out)")
        else:
            L.append("  msg  seconds  calls  context(in)  cached      out   money($)   cumulative($)")
        cum = 0.0
        for x in c["rows"]:
            cum += x["money"]
            sec = "-" if x["seconds"] is None else "%.1f" % x["seconds"]
            if res:
                L.append("  %3d  %7s  %5.1f  %5d  %11d  %6d  %7d  %9.5f   %12.5f   %d/%d" % (x["turn"], sec, x.get("queue", 0.0), x["calls"], x["context"], x["cached"], x["out"], x["money"], cum, x["moved_in"], x["moved_out"]))
            else:
                L.append("  %3d  %7s  %5d  %11d  %6d  %7d  %9.5f   %12.5f" % (x["turn"], sec, x["calls"], x["context"], x["cached"], x["out"], x["money"], cum))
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
    ap.add_argument("--gateway", default=None, help="the gateway's log: with it every call is counted once, in the turn it belongs to (default: the calls as the records hold them)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    try:
        with open(os.path.expanduser(a.prices), encoding="utf-8") as f:
            prices = json.load(f)
    except (OSError, ValueError):
        prices = {}
    res_by_alias = None
    if a.gateway:
        every = rc.load_runs(a.results)                      # all runs of the file: the reconciliation needs the neighbours of a run to give a late call to the right one
        runs = final_attempts([r for r in every if r.get("scenario") == "long_session" and not r.get("halted")])
        by_alias = defaultdict(list)
        for r in every:
            by_alias[r["model_alias"]].append(r)
        res_by_alias = {alias: rc.reconcile_alias(alias, by_alias[alias], lambda t0, t1: rc.load_gateway(a.gateway, t0, t1), prices) for alias in sorted({r["model_alias"] for r in runs})}
    else:
        runs = final_attempts(load(a.results))
    if not runs:
        print("no long_session runs in %s" % a.results)
        return 1
    body = text(runs, prices, res_by_alias)
    print(body)
    if a.out:
        with open(os.path.expanduser(a.out), "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
