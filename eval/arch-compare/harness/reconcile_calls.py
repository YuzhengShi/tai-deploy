#!/usr/bin/env python3
"""Reconciliation of the run records with the gateway's own log (design session, 2026-12-03, after the B block): a model call is recorded in a turn when its row falls into the turn's window
[t_send - 0.5, t_writer + 1.0] (arch_run.py do_turn), so a writer call that finishes late is missed, and a call can fall into two windows. This script only READS the records and the gateway log and lists, by
call_id, the kinds of difference, then the net difference per cell (architecture x model): calls, tokens and list-price money. It changes nothing; the frozen analysis does not use it (it has the numbers of
the records); the report puts its figures beside the analysis's.

  python3 reconcile_calls.py RESULTS.jsonl [--gateway ~/tai-arch/logs/gateway.jsonl] [--prices ~/tai-arch/prices.json] [--model h] [--out FILE]

For each model alias in the file, the gateway's calls are those of the alias and its "-writer" alias (event ok or fail; the rows of any other alias that fall in the window are ignored: a window can hold another
alias's block) between the first run's first message and a minute after the last run's end. A call's
START is its row's ts minus its seconds (ts is when it finished; the request row of the same call_id shows the same start).
 DUPLICATE   a call_id recorded more than once (two turns of one run, or two runs); the surplus occurrences are the extra.
 MISSED      a call of the gateway log in that window that no record holds (a writer call that finished after the window of its turn); it belongs to the turn in progress when it started.
 CROSS-RUN   a writer call recorded in a run's FIRST turn that STARTED before any session call of that turn started: it cannot be that turn's writer, it is the previous run's last writer call (the run before it in
             the same file and alias). The run that recorded it counts it; the run it belongs to does not.
 CROSS-TURN  the same inside a run: a writer call recorded in turn 2 or later that started before that turn's first session call started belongs to the turn before. The run's total does not change (unless
             the turn before holds it too: then it is also a DUPLICATE); only the turn's own number does. long_session_curve.py counts a turn's calls by this ownership.
 NOT IN LOG  a recorded call_id the gateway log does not hold in that window (it should not happen).
 RESENT      identical session requests inside one turn (the same system, tools and messages in bytes, and the same number of messages and tools): the client sent it again. Each request after the first is
             a resend and is a call of its own (the call counts include them).
 OVERLAP     a session call that started while another call of the same model was running. On a hosted model they run in parallel (only the counts are given: how many, and how many lay wholly inside
             the other call). On the local model there is ONE slot, so the call waited: the seconds it started before the other call ended are its QUEUE seconds, listed by turn (a resend's wait is its own
             and is not counted as the turn's queue). STUDENT WAIT per cell gives the mean seconds the student waited (the records') and the same less the queue.
The truth of a cell is what the gateway log holds, each call once, with each call given to the run it belongs to; the net of a cell is what its records hold minus that truth. Money is a LIST-PRICE
ESTIMATE (the Coding Plan is not billed per token). No key and no student data is printed.
"""
import argparse
import bisect
import datetime
import json
import os
import sys
from collections import defaultdict

CALL_EVENTS = ("ok", "fail")
HOSTED = ("h", "b", "bmax")
ANATOMY = ("system_bytes", "tools_bytes", "messages_bytes", "n_messages", "n_tools")      # what a request of a turn looks like from outside: two with the same values are the same request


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


def call_start(c):
    """When a call began: its ts (the end) less its seconds; the ts itself when the row has no seconds."""
    ts, sec = c.get("ts"), c.get("seconds")
    if ts is None:
        return None
    return ts - sec if isinstance(sec, (int, float)) else ts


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


def final_valid(runs):
    """The indexes of the runs the analysis would keep: the highest attempt of each (arch, scenario, k), if it is valid."""
    best = {}
    for i, r in enumerate(runs):
        key = (r.get("arch"), r.get("scenario"), r.get("k"))
        if key not in best or (r.get("attempt") or 0) >= (runs[best[key]].get("attempt") or 0):
            best[key] = i
    return sorted(i for i in best.values() if not runs[i].get("invalid"))


def reconcile_alias(alias, runs, gw_rows_fn, prices, slack_end=60.0):
    """runs: the attempts of one alias, any order. gw_rows_fn(t_min, t_max) -> {call_id: row}. Returns the lists, the owner of every call and the per-cell tallies."""
    runs = sorted(runs, key=run_start)
    starts = [run_start(r) for r in runs]
    # the alias's own rows only: the window of one alias can hold another alias's calls (tier 2: the a2b block of B ran between a2h and long_h of H), and those are not this alias's calls
    gw = {cid: row for cid, row in gw_rows_fn(starts[0] - 5.0, max(run_end(r) for r in runs) + slack_end).items() if row.get("alias") in (alias, alias + "-writer")}
    p = price_of(prices, alias)
    occ = defaultdict(list)                       # call_id -> [(run index, turn index, call)] in the order of the records
    first_session = {}                            # (run index, turn index) -> the start of the earliest session call of that turn
    for i, r in enumerate(runs):
        for ti, t in enumerate(r.get("turns") or []):
            sess = [call_start(c) for c in t.get("gateway_calls") or [] if c.get("role") == "session" and c.get("event") in CALL_EVENTS and call_start(c) is not None]
            if sess:
                first_session[(i, ti)] = min(sess)
            for c in t.get("gateway_calls") or []:
                if c.get("event") in CALL_EVENTS and c.get("call_id"):
                    occ[c["call_id"]].append((i, ti, c))

    def stray_of(i, ti, c):
        """None, or where a writer call recorded in turn ti of run i really belongs: (run, turn, "turn" | "run"): it started before the first session call of the turn it is recorded in."""
        if c.get("role") != "writer" or (i, ti) not in first_session:
            return None
        st = call_start(c)
        if st is None or st >= first_session[(i, ti)]:
            return None
        if ti >= 1:
            return i, ti - 1, "turn"
        if i >= 1:
            return i - 1, max(len(runs[i - 1].get("turns") or []) - 1, 0), "run"
        return None

    owner, duplicates, cross, cross_turn, missed, not_in_log = {}, {}, [], [], [], []      # owner: call_id -> (run index, turn index)
    for cid, os_ in occ.items():
        if len(os_) > 1:
            duplicates[cid] = os_
        i0, t0, c0 = os_[0]
        s0 = stray_of(i0, t0, c0)
        owner[cid] = (s0[0], s0[1]) if s0 else (i0, t0)
        if s0 and s0[2] == "run":
            cross.append((cid, i0, s0[0], c0))
        if cid not in gw:
            not_in_log.append((cid, i0, c0))
        for i, ti, c in os_:                      # every occurrence that is a stray of its own turn: the first one, or the second one of a duplicate
            s = stray_of(i, ti, c)
            if s and s[2] == "turn":
                cross_turn.append((cid, i, ti, s[1], any(i2 == i and t2 == s[1] for i2, t2, _c in os_), c))
    turn_starts = {i: [(t.get("t_send") or 0) - 0.5 for t in r.get("turns") or []] for i, r in enumerate(runs)}
    for cid, row in gw.items():
        if cid not in occ:
            k = max(bisect.bisect_right(starts, row.get("ts") or 0) - 1, 0)
            tk = max(bisect.bisect_right(turn_starts[k], call_start(row) or 0) - 1, 0)
            owner[cid] = (k, tk)
            missed.append((cid, k, row))
    # resends: identical session requests inside one turn
    resend_ids, resends = set(), []
    for i, r in enumerate(runs):
        for ti, t in enumerate(r.get("turns") or []):
            groups = defaultdict(list)
            for q in t.get("gateway_requests") or []:
                if q.get("role") == "session":
                    groups[tuple(q.get(f) for f in ANATOMY)].append(q)
            for qs in groups.values():
                if len(qs) > 1:
                    qs.sort(key=lambda q: q.get("ts") or 0)
                    resend_ids.update(q.get("call_id") for q in qs[1:])
                    resends.append((i, ti, qs))
    # overlap and queue, from the gateway's own rows
    spans = sorted((call_start(row), row["ts"], cid, row.get("role")) for cid, row in gw.items() if row.get("ts") is not None and isinstance(row.get("seconds"), (int, float)))
    queue, overlap_n, inside_n, overlap_list = {}, 0, 0, []      # queue: call_id -> (seconds waited, call_id it waited behind)
    for s, e, cid, role in spans:
        if role != "session":
            continue
        running = [(e2, cid2) for (s2, e2, cid2, _r2) in spans if cid2 != cid and s2 < s < e2]
        if not running:
            continue
        overlap_n += 1
        inside = any(e2 >= e for e2, _c in running)
        inside_n += 1 if inside else 0
        behind = [(e2, cid2) for e2, cid2 in running if e2 < e]
        if behind:
            e2, cid2 = max(behind)
            queue[cid] = (e2 - s, cid2)
        overlap_list.append((cid, [(cid2, gw[cid2].get("role")) for _e2, cid2 in running], inside, (max(behind)[0] - s) if behind else 0.0))
    queue_by_turn, resend_wait = defaultdict(float), defaultdict(float)
    for cid, (wait, _behind) in queue.items():
        if cid in owner:
            (resend_wait if cid in resend_ids else queue_by_turn)[owner[cid]] += wait
    cells = defaultdict(lambda: {"records": blank(), "truth": blank(), "net": blank(), "resend_calls": 0})
    for cid, os_ in occ.items():
        for i, _ti, c in os_:
            add(cells[(alias, runs[i].get("arch"))]["records"], c, p)
    for cid, row in gw.items():
        cell = cells[(alias, runs[owner[cid][0]].get("arch"))]
        add(cell["truth"], row, p)
        cell["resend_calls"] += 1 if cid in resend_ids else 0
    for cell in cells.values():
        for k in ("calls", "in", "cached", "out", "usd"):
            cell["net"][k] = cell["records"][k] - cell["truth"][k]
    wait_cells = defaultdict(lambda: {"turns": 0, "seconds": 0.0, "queue": 0.0, "queued_turns": 0})
    for i in final_valid(runs):
        for ti, t in enumerate(runs[i].get("turns") or []):
            w = wait_cells[(alias, runs[i].get("arch"))]
            q = queue_by_turn.get((i, ti), 0.0)
            w["turns"] += 1
            w["seconds"] += t.get("seconds") or 0.0
            w["queue"] += q
            w["queued_turns"] += 1 if q > 0 else 0
    return {"alias": alias, "runs": runs, "window": (starts[0] - 5.0, max(run_end(r) for r in runs) + slack_end), "gateway_calls": len(gw), "duplicates": duplicates, "cross": cross, "cross_turn": cross_turn,
            "missed": missed, "not_in_log": not_in_log, "cells": dict(cells), "owner": owner, "resends": resends, "resend_ids": resend_ids, "queue": queue, "queue_by_turn": dict(queue_by_turn),
            "resend_wait": dict(resend_wait), "overlap": {"n": overlap_n, "inside": inside_n}, "overlap_list": overlap_list, "wait_cells": dict(wait_cells), "gateway": gw}


def label(runs, i, ti=None):
    r = runs[i]
    s = "%s %s k%s" % (r.get("arch"), r.get("scenario"), r.get("k"))
    if r.get("attempt"):
        s += " attempt %s" % r.get("attempt")
    return s + (" turn %d" % (ti + 1) if ti is not None else "")


def text(results, details=False):
    """details: also list, for a hosted model, each session call that started while another call ran (by default only the counts, as the design session asked)."""
    L = ["RECONCILIATION OF THE RECORDS WITH THE GATEWAY LOG (reads only; money = LIST-PRICE ESTIMATE, the Coding Plan is not billed per token)", ""]
    for res in results:
        runs, a, gw = res["runs"], res["alias"], res["gateway"]
        recs = sum(c["records"]["calls"] for c in res["cells"].values())
        resent = sum(c["resend_calls"] for c in res["cells"].values())
        L.append("model %s: %d run attempts; records hold %d calls; the gateway log holds %d calls of %s and %s-writer in the window (the calls include %d resend(s))" % (a, len(runs), recs, res["gateway_calls"], a, a, resent))
        L.append("  DUPLICATE %d call_id(s) recorded more than once (surplus %d calls)" % (len(res["duplicates"]), sum(len(v) - 1 for v in res["duplicates"].values())))
        for cid, os_ in sorted(res["duplicates"].items()):
            c = os_[0][2]
            L.append("    %s %s in %d, out %d: %s" % (cid, c.get("role"), c.get("in") or 0, c.get("out") or 0, "; ".join(label(runs, i, ti) for i, ti, _c in os_)))
        L.append("  MISSED %d call(s) of the log that no record holds" % len(res["missed"]))
        for cid, i, row in sorted(res["missed"], key=lambda x: x[2].get("ts") or 0):
            L.append("    %s %s in %d, out %d, ts %.3f: belongs to %s" % (cid, row.get("role"), row.get("in") or 0, row.get("out") or 0, row.get("ts") or 0, label(runs, i, res["owner"][cid][1])))
        L.append("  CROSS-RUN %d writer call(s) recorded in a run's first turn that started before its first session call: they belong to the run before it" % len(res["cross"]))
        for cid, i, j, c in sorted(res["cross"], key=lambda x: x[3].get("ts") or 0):
            L.append("    %s in %d, out %d: recorded in %s, belongs to %s" % (cid, c.get("in") or 0, c.get("out") or 0, label(runs, i, 0), label(runs, j, res["owner"][cid][1])))
        also = sum(1 for x in res["cross_turn"] if x[4])
        L.append("  CROSS-TURN %d writer call(s) recorded in a turn after the first that started before that turn's first session call: they belong to the turn before (%d of them the turn before holds too: duplicates)" % (len(res["cross_turn"]), also))
        for cid, i, ti, tj, dup, c in sorted(res["cross_turn"], key=lambda x: x[5].get("ts") or 0):
            L.append("    %s in %d, out %d: recorded in %s, belongs to turn %d%s" % (cid, c.get("in") or 0, c.get("out") or 0, label(runs, i, ti), tj + 1, " (also recorded there)" if dup else ""))
        L.append("  NOT IN LOG %d recorded call(s) the gateway log does not hold" % len(res["not_in_log"]))
        for cid, i, c in res["not_in_log"][:20]:
            L.append("    %s recorded in %s" % (cid, label(runs, i)))
        L.append("  RESENT %d turn(s) with identical session requests (%d resend(s) in all); each resend is a call of its own and is in the call counts" % (len(res["resends"]), sum(len(qs) - 1 for _i, _t, qs in res["resends"])))
        if a not in HOSTED or res["resends"]:
            for i, ti, qs in res["resends"]:
                t0 = qs[0].get("ts") or 0
                outs = []
                for q in qs:
                    row = gw.get(q.get("call_id")) or {}
                    outs.append("%s %.0f s" % (row.get("event") or "not in log", row.get("seconds") or 0))
                L.append("    %s: %d identical requests (%d bytes of messages) at %s s; calls: %s" % (label(runs, i, ti), len(qs), qs[0].get("messages_bytes") or 0, ", ".join("+%.1f" % ((q.get("ts") or 0) - t0) for q in qs), ", ".join(outs)))
        if a in HOSTED:
            L.append("  OVERLAP %d session call(s) started while another call of the model was running (a hosted model runs them in parallel: nothing waits); %d of them lay wholly inside the other call" % (res["overlap"]["n"], res["overlap"]["inside"]))
            if details:
                for cid, running, inside, q in res["overlap_list"]:
                    L.append("    %s: started while %s ran; %s" % (label(runs, *res["owner"][cid]), ", ".join("%s %s" % (r2, c2) for c2, r2 in running), "wholly inside it" if inside else "the other call ended %.1f s after it began" % q))
        else:
            waited = sorted(res["queue_by_turn"].items())
            L.append("  OVERLAP %d session call(s) started while another call was running; the model has ONE slot, so %d of them waited (queue seconds below; a resend's wait is its own: %d call(s), %.1f s)" % (
                res["overlap"]["n"], len(res["queue"]), sum(1 for c in res["queue"] if c in res["resend_ids"]), sum(res["resend_wait"].values())))
            for (i, ti), sec in waited:
                L.append("    %s: queued %.1f s" % (label(runs, i, ti), sec))
            L.append("  STUDENT WAIT per cell, the analysis's runs (final attempts, valid): mean seconds per turn, the mean queue seconds, and the mean less the queue")
            for (alias, arch), w in sorted(res["wait_cells"].items(), key=lambda kv: str(kv[0])):
                n = w["turns"] or 1
                L.append("    %-3s %-4s %4d turns | mean %.1f s | mean queue %.2f s (%d turns queued) | mean less queue %.1f s" % (alias, arch, w["turns"], w["seconds"] / n, w["queue"] / n, w["queued_turns"], (w["seconds"] - w["queue"]) / n))
        L.append("  PER CELL (records - truth): calls, input tokens, cached, output tokens, list-price $; the call counts include resends")
        for (alias, arch), cell in sorted(res["cells"].items(), key=lambda kv: str(kv[0])):
            n, rr, tt = cell["net"], cell["records"], cell["truth"]
            L.append("    %-3s %-4s records %4d calls | truth %4d calls (of which %d resent) | net %+d calls, %+d in, %+d cached, %+d out, %+.6f $" % (alias, arch, rr["calls"], tt["calls"], cell["resend_calls"], n["calls"], n["in"], n["cached"], n["out"], n["usd"]))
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
    ap.add_argument("--details", action="store_true", help="for a hosted model, also list the overlapping session calls (by default only the counts)")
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
    body = text(results, a.details)
    print(body)
    if a.out:
        with open(os.path.expanduser(a.out), "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
