#!/usr/bin/env python3
"""The pilot's numbers, per run and per model cell, from the raw records (not the analysis: the pilot is not counted and its files may hold a model cell the analysis does not know, bmax).

  python3 pilot_summary.py RESULTS.jsonl [RESULTS2.jsonl ...] [--prices ~/tai-arch/prices.json] [--gateway ~/tai-arch/logs/gateway.jsonl]

--gateway fills `reasoning_chars` and `replay` (matched by call_id) into runs whose records lack them, in memory only: the pilot's records predate those fields.

What the design session asked for after the pilot (design 8.5), for H, B (effort low) and B-max:
  - seconds: of each model call (the gateway's), and what the student waited (a turn's);
  - tokens: in, cached, out (thinking included) and `reasoning` (the provider's own count of the thinking tokens; "-" when the usage object does not give it);
  - how many calls stopped at the output cap (finish_reason length), and how many were ended by the content filter (what it looked like: the finish reason or the error text);
  - the replay of thinking: how many requests of the tool loops sent reasoning back (`replay.with_reasoning` > 0), and every failed call with its status and error (a 400 in a tool loop is the
    thing to look for);
  - the money, from the price list (cache and no-cache readings), and the run's validity (an invalid attempt is shown with its reason).
Prints no key and no student data (the synthetic students' words are not printed).
"""
import json
import os
import sys
from collections import defaultdict


def load(paths):
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        pass
    return [r for r in rows if r.get("kind") != "env"]


def gateway_index(path):
    """call_id -> {reasoning_chars, replay} from the gateway's own log (read-only), for run records that predate those two fields (the pilot of 2026-12-03: the gateway logged them, the record did not)."""
    idx = {}
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            cid = r.get("call_id")
            if not cid:
                continue
            if r.get("event") == "ok" and "reasoning_chars" in r:
                idx.setdefault(cid, {})["reasoning_chars"] = r["reasoning_chars"]
            elif r.get("event") == "request" and r.get("replay") is not None:
                idx.setdefault(cid, {})["replay"] = r["replay"]
    return idx


def enrich(runs, idx):
    """Fill `reasoning_chars` on the answered calls and `replay` on the requests that lack them, in memory only (the raw records are not touched). Returns how many fields were filled."""
    n = 0
    for r in runs:
        for t in r.get("turns") or []:
            for c in t.get("gateway_calls") or []:
                found = idx.get(c.get("call_id")) or {}
                if c.get("event") == "ok" and "reasoning_chars" not in c and "reasoning_chars" in found:
                    c["reasoning_chars"] = found["reasoning_chars"]
                    n += 1
            for q in t.get("gateway_requests") or []:
                found = idx.get(q.get("call_id")) or {}
                if "replay" not in q and "replay" in found:
                    q["replay"] = found["replay"]
                    n += 1
    return n


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def num(x, nd=1):
    return "-" if x is None else (("%." + str(nd) + "f") % x if isinstance(x, float) else str(x))


def price_for(prices, model):
    p = prices.get("b" if model == "bmax" else model) or {}
    return p.get("input_per_mtok", 0.0), p.get("cached_input_per_mtok", p.get("input_per_mtok", 0.0)), p.get("output_per_mtok", 0.0)


def money(calls, price):
    pin, pcache, pout = price
    cache = nocache = 0.0
    for c in calls:
        if c.get("event") != "ok":
            continue
        tin, cached, out = c.get("in") or 0, c.get("cached") or 0, c.get("out") or 0
        cache += (max(tin - cached, 0) * pin + cached * pcache + out * pout) / 1e6
        nocache += (tin * pin + out * pout) / 1e6
    return cache, nocache


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        raise SystemExit(__doc__)
    prices = {}
    if "--prices" in args:
        i = args.index("--prices")
        with open(os.path.expanduser(args[i + 1]), encoding="utf-8") as f:
            prices = json.load(f)
        del args[i:i + 2]
    gateway = None
    if "--gateway" in args:
        i = args.index("--gateway")
        gateway = args[i + 1]
        del args[i:i + 2]
    runs = load(args)
    filled = enrich(runs, gateway_index(gateway)) if gateway else 0
    print("%d run attempts in %s" % (len(runs), ", ".join(os.path.basename(a) for a in args)))
    if gateway:
        print("(%d fields, reasoning_chars and replay, filled in memory from the gateway log: these records predate them)" % filled)
    print("MONEY = LIST-PRICE ESTIMATE: the Coding Plan is not billed per token; every $ below is the tokens measured times the price list (%s)\n" % (prices.get("billing") and "results/prices-20261203.json" or "no price list given"))
    by_cell = defaultdict(list)
    print("%-6s %-3s %-22s %3s %-8s %7s | %5s %6s %8s %8s %6s %6s %7s | %4s %5s %-9s | %8s %8s" % ("model", "arch", "scenario", "try", "valid", "wait s", "calls", "med s", "in", "cached", "out", "think", "thinkch", "len", "block", "replay", "$cache", "$nocache"))
    for r in sorted(runs, key=lambda r: (r.get("model_alias"), r.get("arch"), r.get("scenario"), r.get("k", 0), r.get("attempt", 0))):
        model = r.get("model_alias")
        turns = r.get("turns") or []
        calls = [c for t in turns for c in (t.get("gateway_calls") or [])]
        sess = [c for c in calls if c.get("role") == "session" and c.get("event") == "ok"]
        reqs = [q for t in turns for q in (t.get("gateway_requests") or []) if q.get("role") == "session"]
        replayed = sum(1 for q in reqs if (q.get("replay") or {}).get("with_reasoning"))
        mode = next((q["replay"].get("mode") for q in reqs if isinstance(q.get("replay"), dict)), None)
        c_cache, c_nocache = money(calls, price_for(prices, model))
        ok = [c for c in calls if c.get("event") == "ok"]
        think = [c.get("reasoning") for c in ok if c.get("reasoning") is not None]
        chars = [c.get("reasoning_chars") for c in ok if c.get("reasoning_chars") is not None]      # the reasoning text the answers actually carried
        lens = sum(1 for c in ok if c.get("finish_reason") == "length")
        blocks = r.get("refusals", 0)
        wait = sum(t.get("seconds") or 0 for t in turns)
        valid = "valid" if not r.get("invalid") else "INVALID"
        print("%-6s %-3s %-22s %3s %-8s %7s | %5d %6s %8d %8d %6d %6s %7s | %4d %5d %-9s | %8.4f %8.4f" % (
            model, r.get("arch"), r.get("scenario"), r.get("attempt"), valid, num(wait), len(sess), num(median([c.get("seconds") for c in sess])),
            sum(c.get("in") or 0 for c in ok), sum(c.get("cached") or 0 for c in ok), sum(c.get("out") or 0 for c in ok),
            str(sum(think)) if think else "-", str(sum(chars)) if chars else "-", lens, blocks, ("%s %d/%d" % (mode or "-", replayed, len(reqs))) if reqs else "-", c_cache, c_nocache))
        if r.get("invalid"):
            print("       invalid: %s" % str(r["invalid"])[:240])
        by_cell[(model, r.get("arch"))].append((r, calls, ok, sess, think, lens, blocks, replayed, len(reqs), c_cache, c_nocache, chars))
        for c in calls:
            if c.get("event") == "fail":
                print("       failed call (%s, %s): status %s | %s" % (c.get("alias"), c.get("role"), c.get("status"), str(c.get("error") or "")[:200]))
            elif c.get("event") == "ok" and c.get("finish_reason") in ("content_filter", "sensitive"):
                print("       content filter: finish_reason %s (%s call)" % (c.get("finish_reason"), c.get("role")))
    print("\nper model cell (all attempts):")
    print("%-6s %-3s %5s %6s | %6s %6s %8s %8s %7s %7s %8s | %4s %5s | replay with reasoning | %8s %8s | $/run" % ("model", "arch", "runs", "valid", "calls", "med s", "in", "cached", "out", "think", "thinkch", "len", "block", "$cache", "$nocache"))
    for (model, arch), items in sorted(by_cell.items()):
        calls = [c for it in items for c in it[2]]
        sess = [c for it in items for c in it[3]]
        think = [x for it in items for x in it[4]]
        chars = [x for it in items for x in it[11]]
        n_valid = sum(1 for it in items if not it[0].get("invalid"))
        cc, nc = sum(it[9] for it in items), sum(it[10] for it in items)
        print("%-6s %-3s %5d %6d | %6d %6s %8d %8d %7d %7s %8s | %4d %5d | %d of %d requests          | %8.4f %8.4f | %.4f" % (
            model, arch, len(items), n_valid, len(sess), num(median([c.get("seconds") for c in sess])), sum(c.get("in") or 0 for c in calls), sum(c.get("cached") or 0 for c in calls),
            sum(c.get("out") or 0 for c in calls), str(sum(think)) if think else "-", str(sum(chars)) if chars else "-", sum(it[5] for it in items), sum(it[6] for it in items), sum(it[7] for it in items), sum(it[8] for it in items), cc, nc, cc / len(items)))
    print("\nthink = the provider's own count of thinking tokens when its usage object gives one (summed over the calls that did); '-' means it did not.")
    print("thinkch = the characters of reasoning text the answers actually carried (about 4 per token). On the Coding Plan endpoint the provider's count can include the ANSWER's tokens when no reasoning text comes")
    print("back (probe of 2026-12-03: reasoning_tokens 2 of 3 with thinking disabled, 32 of 33 after a tool result at effort low), so thinkch is the one that says whether the model thought.")


if __name__ == "__main__":
    main()
