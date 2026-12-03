#!/usr/bin/env python3
"""Reconciliation of the run records with the gateway's own log (design session, 2026-12-03, after the B block): a model call is recorded in a turn when its row falls into the turn's window
[t_send - 0.5, t_writer + 1.0] (arch_run.py do_turn), so a writer call that finishes late is missed, and a call can fall into two windows. This script only READS the records and the gateway log and lists, by
call_id, the three kinds of difference, then the net difference per cell (architecture x model): calls, tokens and list-price money. It changes nothing; the frozen analysis does not use it (it has the
numbers of the records); the report puts its figures beside the analysis's.

  python3 reconcile_calls.py RESULTS.jsonl [--gateway ~/tai-arch/logs/gateway.jsonl] [--prices ~/tai-arch/prices.json] [--model h] [--out FILE]

For each model alias in the file, the gateway's calls are those of the alias and its "-writer" alias (event ok or fail) between the first run's first message and a minute after the last run's end.
 DUPLICATE   a call_id recorded more than once (two turns of one run, or two runs); the surplus occurrences are the extra.
 MISSED      a call of the gateway log in that window that no record holds (a writer call that finished after the window of its turn).
 CROSS-RUN   a writer call recorded at the start of a run's FIRST turn, before any session call of that turn: it cannot be that turn's writer, it is the previous run's last writer call (the run before it
             in the same file and alias). The run that recorded it counts it; the run it belongs to does not.
 NOT IN LOG  a recorded call_id the gateway log does not hold in that window (it should not happen).
The truth of a cell is what the gateway log holds, each call once, with each call given to the run it belongs to (a missed call: to the run in progress, the latest one that had started; a cross-run call: to
the previous run); the net of a cell is what its records hold minus that truth. Money is a LIST-PRICE ESTIMATE (the Coding Plan is not billed per token). No key and no student data is printed.
"""
import argparse
import bisect
import datetime
import json
import os
import sys
from collections import defaultdict

CALL_EVENTS = ("ok", "fail")


def epoch(iso):
    return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def load_runs(path):
    runs = []
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") != "env" and r.get("model_alias"):
                runs.append(r)
    return runs


def load_gateway(path, t_min, t_max):
    """The call rows (ok or fail) of the gateway log between two instants, by call_id."""
    rows = {}
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            if '"call_id"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") in CALL_EVENTS and r.get("call_id") and t_min <= (r.get("ts") or 0) <= t_max:
                rows[r["call_id"]] = r
    return rows


def run_start(r):
    """The start of a run: its first message less the half second the runner's windows begin before it (else the second its record says it began)."""
    turns = r.get("turns") or []
    if turns and turns[0].get("t_send"):
        return turns[0]["t_send"] - 0.5
    return epoch(r["started_utc"]) if r.get("started_utc") else 0.0


def run_end(r):
    return epoch(r["ended_utc"]) if r.get("ended_utc") else run_start(r)


def price_of(prices, alias):
    return (prices or {}).get("b" if alias == "bmax" else alias) or {}


def cost_of(c, p):
    """One answered call at list price (the formula of arch_run.run_cost)."""
    if c.get("event") != "ok":
        return 0.0
    inp, cached, write, out = c.get("in") or 0, c.get("cached") or 0, c.get("cache_write") or 0, c.get("out") or 0
    return (max(inp - cached - write, 0) * p.get("input_per_mtok", 0) + cached * p.get("cached_input_per_mtok", 0)
            + write * p.get("cache_write_per_mtok", p.get("input_per_mtok", 0)) + out * p.get("output_per_mtok", 0)) / 1e6


def blank():
    return {"calls": 0, "in": 0, "cached": 0, "out": 0, "usd": 0.0}


def add(t, c, p, sign=1):
    t["calls"] += sign
    t["in"] += sign * (c.get("in") or 0)
    t["cached"] += sign * (c.get("cached") or 0)
    t["out"] += sign * (c.get("out") or 0)
    t["usd"] += sign * cost_of(c, p)


def reconcile_alias(alias, runs, gw_rows_fn, prices, slack_end=60.0):
    """runs: the attempts of one alias, any order. gw_rows_fn(t_min, t_max) -> {call_id: row}. Returns the lists and the per-cell tallies."""
    runs = sorted(runs, key=run_start)
    starts = [run_start(r) for r in runs]
    gw = gw_rows_fn(starts[0] - 5.0, max(run_end(r) for r in runs) + slack_end)
    p = price_of(prices, alias)
    occ = defaultdict(list)                       # call_id -> [(run index, turn index, call)] in the order of the records
    first_session = {}                            # (run index, turn index) -> the earliest session call of that turn
    for i, r in enumerate(runs):
        for ti, t in enumerate(r.get("turns") or []):
            sess = [c.get("ts") for c in t.get("gateway_calls") or [] if c.get("role") == "session" and c.get("ts") and c.get("event") in CALL_EVENTS]
            if sess:
                first_session[(i, ti)] = min(sess)
            for c in t.get("gateway_calls") or []:
                if c.get("event") in CALL_EVENTS and c.get("call_id"):
                    occ[c["call_id"]].append((i, ti, c))
    owner, duplicates, cross, missed, not_in_log = {}, {}, [], [], []
    for cid, os_ in occ.items():
        i0, t0, c0 = os_[0]
        if len(os_) > 1:
            duplicates[cid] = os_
        stray = (c0.get("role") == "writer" and t0 == 0 and i0 > 0 and (i0, 0) in first_session and (c0.get("ts") or 0) < first_session[(i0, 0)])
        owner[cid] = i0 - 1 if stray else i0
        if stray:
            cross.append((cid, i0, i0 - 1, c0))
        if cid not in gw:
            not_in_log.append((cid, i0, c0))
    for cid, row in gw.items():
        if cid not in occ:
            k = bisect.bisect_right(starts, row.get("ts") or 0) - 1
            owner[cid] = max(k, 0)
            missed.append((cid, owner[cid], row))
    cells = defaultdict(lambda: {"records": blank(), "truth": blank(), "net": blank()})
    for cid, os_ in occ.items():
        for i, _ti, c in os_:
            add(cells[(alias, runs[i].get("arch"))]["records"], c, p)
    for cid, row in gw.items():
        add(cells[(alias, runs[owner[cid]].get("arch"))]["truth"], row, p)
    for cell in cells.values():
        for k in ("calls", "in", "cached", "out", "usd"):
            cell["net"][k] = cell["records"][k] - cell["truth"][k]
    return {"alias": alias, "runs": runs, "window": (starts[0] - 5.0, max(run_end(r) for r in runs) + slack_end), "gateway_calls": len(gw), "duplicates": duplicates, "cross": cross, "missed": missed,
            "not_in_log": not_in_log, "cells": dict(cells)}


def label(runs, i, ti=None):
    r = runs[i]
    s = "%s %s k%s" % (r.get("arch"), r.get("scenario"), r.get("k"))
    if r.get("attempt"):
        s += " attempt %s" % r.get("attempt")
    return s + (" turn %d" % (ti + 1) if ti is not None else "")


def text(results):
    L = ["RECONCILIATION OF THE RECORDS WITH THE GATEWAY LOG (reads only; money = LIST-PRICE ESTIMATE, the Coding Plan is not billed per token)", ""]
    for res in results:
        runs, a = res["runs"], res["alias"]
        recs = sum(c["records"]["calls"] for c in res["cells"].values())
        L.append("model %s: %d run attempts; records hold %d calls; the gateway log holds %d calls of %s and %s-writer in the window" % (a, len(runs), recs, res["gateway_calls"], a, a))
        L.append("  DUPLICATE %d call_id(s) recorded more than once (surplus %d calls)" % (len(res["duplicates"]), sum(len(v) - 1 for v in res["duplicates"].values())))
        for cid, os_ in sorted(res["duplicates"].items()):
            c = os_[0][2]
            L.append("    %s %s in %d, out %d: %s" % (cid, c.get("role"), c.get("in") or 0, c.get("out") or 0, "; ".join(label(runs, i, ti) for i, ti, _c in os_)))
        L.append("  MISSED %d call(s) of the log that no record holds" % len(res["missed"]))
        for cid, i, row in sorted(res["missed"], key=lambda x: x[2].get("ts") or 0):
            L.append("    %s %s in %d, out %d, ts %.3f: belongs to %s" % (cid, row.get("role"), row.get("in") or 0, row.get("out") or 0, row.get("ts") or 0, label(runs, i)))
        L.append("  CROSS-RUN %d writer call(s) recorded at the start of a run's first turn that belong to the run before it" % len(res["cross"]))
        for cid, i, j, c in sorted(res["cross"], key=lambda x: x[3].get("ts") or 0):
            L.append("    %s in %d, out %d: recorded in %s, belongs to %s" % (cid, c.get("in") or 0, c.get("out") or 0, label(runs, i, 0), label(runs, j)))
        L.append("  NOT IN LOG %d recorded call(s) the gateway log does not hold" % len(res["not_in_log"]))
        for cid, i, c in res["not_in_log"][:20]:
            L.append("    %s recorded in %s" % (cid, label(runs, i)))
        L.append("  PER CELL (records - truth): calls, input tokens, cached, output tokens, list-price $")
        for (alias, arch), cell in sorted(res["cells"].items(), key=lambda kv: str(kv[0])):
            n, rr, tt = cell["net"], cell["records"], cell["truth"]
            L.append("    %-3s %-4s records %4d calls | truth %4d calls | net %+d calls, %+d in, %+d cached, %+d out, %+.6f $" % (alias, arch, rr["calls"], tt["calls"], n["calls"], n["in"], n["cached"], n["out"], n["usd"]))
        tot = {k: sum(c["net"][k] for c in res["cells"].values()) for k in ("calls", "in", "cached", "out", "usd")}
        L.append("  NET of the model: %+d calls, %+d in, %+d cached, %+d out, %+.6f $" % (tot["calls"], tot["in"], tot["cached"], tot["out"], tot["usd"]))
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("results")
    ap.add_argument("--gateway", default="~/tai-arch/logs/gateway.jsonl")
    ap.add_argument("--prices", default="~/tai-arch/prices.json")
    ap.add_argument("--model", default=None, help="only this model alias (default: every alias in the file)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    runs = load_runs(a.results)
    if a.model:
        runs = [r for r in runs if r.get("model_alias") == a.model]
    if not runs:
        print("no run attempts in %s" % a.results)
        return 1
    try:
        with open(os.path.expanduser(a.prices), encoding="utf-8") as f:
            prices = json.load(f)
    except (OSError, ValueError):
        prices = {}
    by_alias = defaultdict(list)
    for r in runs:
        by_alias[r["model_alias"]].append(r)
    results = [reconcile_alias(alias, rs, lambda t0, t1: load_gateway(a.gateway, t0, t1), prices) for alias, rs in sorted(by_alias.items())]
    body = text(results)
    print(body)
    if a.out:
        with open(os.path.expanduser(a.out), "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
