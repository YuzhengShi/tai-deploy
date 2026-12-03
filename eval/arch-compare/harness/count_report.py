#!/usr/bin/env python3
"""The numbers of one counted segment, for the owner and the design session (the usage gate of design 11: after the hosted H block, and again after B, the batch stops, these numbers are
reported, and the owner looks at the plan's usage page in the z.ai console before the next block starts).

  python3 count_report.py MODEL [--results ~/tai-arch/results/arch-main.jsonl] [--gateway ~/tai-arch/logs/gateway.jsonl] [--write FILE]

Reads every attempt of MODEL (h, b or bmax) in the counted results file and prints: the attempts (valid, invalid, halted), the time they span, the number of model calls sent (answered and
failed; session, writer and other), the tokens (input, cached, output; output includes thinking) and the list-price estimate. It also counts the gateway log's calls of the same aliases in the
same time window, as a cross-check against the run records. With --write the text is saved to FILE (the gate file that `count.sh` requires before the next block).
Prints no key and no student data.
"""
import argparse
import datetime
import json
import os
import sys


def epoch(iso):
    return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def load_results(path, model):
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
            if r.get("kind") != "env" and r.get("model_alias") == model:
                rows.append(r)
    return rows


def segment(rows):
    """Numbers of the attempts in `rows` (one model's records)."""
    out = {"attempts": len(rows), "valid": 0, "invalid": 0, "halted": 0, "calls": {"session": 0, "writer": 0, "other": 0}, "answered": 0, "failed": 0,
           "in": 0, "cached": 0, "out": 0, "cost": 0.0, "first": None, "last": None, "cells": {}}
    for r in rows:
        out["valid" if not r.get("invalid") else "invalid"] += 1
        out["halted"] += 1 if r.get("halted") else 0
        out["cost"] += r.get("cost_usd_list") or 0.0
        if r.get("started_utc") and (out["first"] is None or r["started_utc"] < out["first"]):
            out["first"] = r["started_utc"]
        if r.get("ended_utc") and (out["last"] is None or r["ended_utc"] > out["last"]):
            out["last"] = r["ended_utc"]
        cell = "%s %s" % (r.get("arch"), r.get("model_alias"))
        out["cells"][cell] = out["cells"].get(cell, 0) + 1
        for t in r.get("turns") or []:
            for c in t.get("gateway_calls") or []:
                if c.get("event") not in ("ok", "fail"):
                    continue
                role = c.get("role") if c.get("role") in ("session", "writer") else "other"
                out["calls"][role] += 1
                if c.get("event") == "ok":
                    out["answered"] += 1
                    out["in"] += c.get("in") or 0
                    out["cached"] += c.get("cached") or 0
                    out["out"] += c.get("out") or 0
                else:
                    out["failed"] += 1
    return out


def gateway_calls(path, model, first, last):
    """Answered and failed calls of the model's two aliases in the gateway log between two UTC instants (a few seconds of slack at each end), or None without a log."""
    p = os.path.expanduser(path)
    if not first or not last or not os.path.exists(p):
        return None
    t0, t1 = epoch(first) - 5, epoch(last) + 5
    n = 0
    with open(p, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") in ("ok", "fail") and r.get("alias") in (model, model + "-writer") and t0 <= (r.get("ts") or 0) <= t1:
                n += 1
    return n


def text(model, seg, gw):
    c = seg["calls"]
    minutes = (epoch(seg["last"]) - epoch(seg["first"])) / 60.0 if seg["first"] and seg["last"] else 0.0
    lines = ["COUNTED SEGMENT: model %s" % model,
             "attempts %d (valid %d, invalid %d, halted %d) between %s and %s UTC (%.0f minutes)" % (seg["attempts"], seg["valid"], seg["invalid"], seg["halted"], seg["first"], seg["last"], minutes),
             "cells: %s" % ", ".join("%s %d" % (k, v) for k, v in sorted(seg["cells"].items())),
             "MODEL CALLS SENT: %d (answered %d, failed %d); session %d, writer %d, other %d" % (c["session"] + c["writer"] + c["other"], seg["answered"], seg["failed"], c["session"], c["writer"], c["other"]),
             "tokens: input %d (cached %d), output %d (output includes thinking)" % (seg["in"], seg["cached"], seg["out"]),
             "gateway log, same aliases and window: %s calls (cross-check of the run records)" % ("%d" % gw if gw is not None else "not available"),
             "list-price estimate: $%.2f (the Coding Plan is not billed per token)" % seg["cost"]]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model")
    ap.add_argument("--results", default="~/tai-arch/results/arch-main.jsonl")
    ap.add_argument("--gateway", default="~/tai-arch/logs/gateway.jsonl")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    rows = load_results(a.results, a.model)
    if not rows:
        print("no counted attempts of model %s in %s" % (a.model, a.results))
        return 1
    seg = segment(rows)
    body = text(a.model, seg, gateway_calls(a.gateway, a.model, seg["first"], seg["last"]))
    print(body)
    if a.write:
        with open(os.path.expanduser(a.write), "w", encoding="utf-8", newline="\n") as f:
            f.write(body + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
