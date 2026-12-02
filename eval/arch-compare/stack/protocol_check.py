#!/usr/bin/env python3
"""Design 8.5 item 12 (the protocol comparison): the same architecture on H and on B sends the model the SAME system prompt and the SAME tool definitions. (Written for Claude Opus 5.5 as B, which pi reached through
its Anthropic client: `system` and `input_schema` against a system message and `parameters`. Since 2026-12-03 B is z.ai's GLM-5.4 and both hosted models speak chat completions, so this
is a plain sameness check; the code still reads both formats.) The gateway's capture of each request (ARCH_CAPTURE=1 when the gateway starts: one JSON file
per request in ~/tai-arch/logs/capture) is compared, text against text:

  python3 protocol_check.py --h h --b b [--ntools 32] [--dir ~/tai-arch/logs/capture] [--since EPOCH]
  python3 protocol_check.py --files H_REQUEST.json B_REQUEST.json

--h and --b are the gateway aliases; for each the NEWEST captured request of that alias with --ntools tools is taken (32 = A3, 5 = A2, 0 = A0 and A1; leave it out for any). Compared:
  - the system prompt (the system messages of the chat format, the `system` field of Anthropic's), exactly;
  - the tool definitions: the set of names, each description exactly, each parameter schema (`parameters` / `input_schema`) after sorting keys; the protocol's own extras
    (`cache_control`, `eager_input_streaming`, `strict`, the `type: function` wrapper) are left out, and so are the schema annotations `$schema` and `title` at the top of a schema,
    which pi's Anthropic conversion drops, and an empty `required` list against none (it always writes the list); they are reported as notes: measured in the dry run, 24 of A3's 32 tools
    carry `$schema` and one carries `title` on H's side only, and 4 have no `required` on H's side;
  - for information: the order of the tools, and the first user message with its message ids, digits and the synthetic student's folder name (it holds the model's alias) blanked.
Exit status 0 when the system prompt and every tool are identical, 1 otherwise (each difference listed with where it begins). Prints no key and no student data: the captures hold the persona and
the synthetic students' words only.
"""
import argparse
import glob
import json
import os
import re
import sys


def text_of(content):
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type", "text") == "text")


def system_text(body):
    parts = []
    if body.get("system"):
        parts.append(text_of(body["system"]))
    for m in body.get("messages") or []:
        if isinstance(m, dict) and m.get("role") in ("system", "developer"):
            parts.append(text_of(m.get("content")))
    return "\n".join(parts)


def tools_of(body):
    """{name: (description, schema)} from either format, and the names in the order sent."""
    out, order = {}, []
    for t in body.get("tools") or []:
        if not isinstance(t, dict):
            continue
        if isinstance(t.get("function"), dict):
            f = t["function"]
            name, desc, schema = f.get("name"), f.get("description") or "", f.get("parameters")
        else:
            name, desc, schema = t.get("name"), t.get("description") or "", t.get("input_schema")
        out[name] = (desc, schema)
        order.append(name)
    return out, order


def first_user_text(body):
    for m in body.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "user":
            return text_of(m.get("content"))
    return ""


def where_differs(a, b, path="$"):
    """The path of the first difference between two JSON values (keys sorted), or None. `a` is H's, `b` is B's."""
    if type(a) is not type(b):
        return "%s (%s against %s)" % (path, type(a).__name__, type(b).__name__)
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return "%s.%s (only in %s's)" % (path, k, "H" if k in a else "B")
            d = where_differs(a[k], b[k], "%s.%s" % (path, k))
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return "%s (%d items against %d)" % (path, len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            d = where_differs(x, y, "%s[%d]" % (path, i))
            if d:
                return d
        return None
    return None if a == b else "%s (%r against %r)" % (path, str(a)[:60], str(b)[:60])


def first_text_difference(a, b):
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return "at character %d: ...%r against ...%r" % (n, a[max(0, n - 20):n + 40], b[max(0, n - 20):n + 40])


# Keys at the TOP of a parameter schema that a protocol's client may add or drop without changing what a tool asks for: the JSON-Schema annotations `$schema` and `title` (the MCP servers send
# both; pi's Anthropic conversion rebuilds `input_schema` from type, properties and required, and drops them). They are reported as a note, never as a difference; any other top-level key that
# one side lacks (`additionalProperties`, `$defs`, `anyOf`, ...) IS a difference, because the model would be shown a different schema.
META_KEYS = ("$schema", "title")
# `required: []` and no `required` at all ask the same of a tool; pi's Anthropic conversion always writes the list (measured in the dry run: 4 of A3's 32 tools have none on H's side). Also a note.


def without_meta(schema):
    if not isinstance(schema, dict):
        return schema
    out = {k: v for k, v in schema.items() if k not in META_KEYS}
    if out.get("required") == []:
        del out["required"]
    return out


def empty_required_side(sh, sb):
    """"H" or "B" when only that side has `required: []` (the other has no `required`), else None."""
    if not (isinstance(sh, dict) and isinstance(sb, dict)):
        return None
    for side, mine, other in (("H", sh, sb), ("B", sb, sh)):
        if mine.get("required") == [] and "required" not in other:
            return side
    return None


def compare(h, b):
    """-> (differences, notes) for two request bodies."""
    diffs, notes = [], []
    sh, sb = system_text(h), system_text(b)
    if sh != sb:
        diffs.append("the system prompts differ (%d against %d characters), %s" % (len(sh), len(sb), first_text_difference(sh, sb)))
    th, oh = tools_of(h)
    tb, ob = tools_of(b)
    for name in sorted(set(th) - set(tb)):
        diffs.append("tool %s only in H's request" % name)
    for name in sorted(set(tb) - set(th)):
        diffs.append("tool %s only in B's request" % name)
    meta = {}
    for name in sorted(set(th) & set(tb)):
        if th[name][0] != tb[name][0]:
            diffs.append("tool %s: the descriptions differ, %s" % (name, first_text_difference(th[name][0], tb[name][0])))
        for k in META_KEYS:
            ink_h, ink_b = isinstance(th[name][1], dict) and k in th[name][1], isinstance(tb[name][1], dict) and k in tb[name][1]
            if ink_h != ink_b:
                meta.setdefault(("annotation " + k, "H" if ink_h else "B"), []).append(name)
        side = empty_required_side(th[name][1], tb[name][1])
        if side:
            meta.setdefault(("empty `required` list", side), []).append(name)
        d = where_differs(without_meta(th[name][1]), without_meta(tb[name][1]))
        if d:
            diffs.append("tool %s: the parameter schemas differ at %s" % (name, d))
    notes.append("system prompt: %d characters; tools: %d in H's request, %d in B's; same order: %s" % (len(sh), len(th), len(tb), "yes" if oh == ob else "NO (%s ... against %s ...)" % (oh[:3], ob[:3])))
    for (k, side), names in sorted(meta.items()):
        notes.append("schema %s only in %s's request, for %d tool(s) (%s%s): a format difference, left out of the comparison" % (k, side, len(names), ", ".join(names[:2]), ", ..." if len(names) > 2 else ""))
    # the first user message: message ids (UUIDs), digits (a clock reads differently on each side) and the synthetic student's folder name (it holds the model's alias) blanked
    uuid = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    norm = lambda s: re.sub(r"(_a#_)[a-z]+(_#_a#_)", r"\1M\2", re.sub(r"\d", "#", re.sub(uuid, "UUID", s)))
    uh, ub = norm(first_user_text(h)), norm(first_user_text(b))
    notes.append("first user message equal with message ids, digits and the student's folder name blanked: %s (%d against %d characters)" % ("yes" if uh == ub else "NO, %s" % first_text_difference(uh, ub), len(uh), len(ub)))
    return diffs, notes


def newest(directory, alias, ntools, since):
    best = None
    for path in glob.glob(os.path.join(directory, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                body = json.load(f)
        except (OSError, ValueError):
            continue
        if body.get("model") != alias or os.path.getmtime(path) < since:
            continue
        if ntools is not None and len(body.get("tools") or []) != ntools:
            continue
        if best is None or os.path.getmtime(path) > best[0]:
            best = (os.path.getmtime(path), path, body)
    return best


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--h", default="h", help="the gateway alias of H (default h)")
    ap.add_argument("--b", default="b", help="the gateway alias of B (default b)")
    ap.add_argument("--ntools", type=int, help="take the requests with this many tools (32 = A3, 5 = A2, 0 = A0 and A1)")
    ap.add_argument("--dir", default=os.path.join(os.path.expanduser(os.environ.get("ARCH_HOME", "~/tai-arch")), "logs", "capture"))
    ap.add_argument("--since", type=float, default=0.0, help="only captures written after this epoch second")
    ap.add_argument("--files", nargs=2, metavar=("H_REQUEST", "B_REQUEST"), help="compare two captured request files")
    a = ap.parse_args(argv)
    if a.files:
        bodies = []
        for p in a.files:
            with open(p, encoding="utf-8") as f:
                bodies.append(json.load(f))
        names = list(a.files)
    else:
        picks = [newest(a.dir, alias, a.ntools, a.since) for alias in (a.h, a.b)]
        for alias, pick in zip((a.h, a.b), picks):
            if pick is None:
                print("no captured request of alias %s%s in %s (start the gateway with ARCH_CAPTURE=1, run the architecture on that model once)" % (alias, "" if a.ntools is None else " with %d tools" % a.ntools, a.dir))
                return 2
        bodies, names = [p[2] for p in picks], [os.path.basename(p[1]) for p in picks]
    diffs, notes = compare(*bodies)
    print("H: %s | B: %s" % tuple(names))
    for n in notes:
        print("  " + n)
    if diffs:
        print("DIFFERENT: the model is not shown the same text on both sides:")
        for d in diffs:
            print("  - " + d)
        return 1
    print("SAME: the system prompt and every tool definition are identical in text; only the protocol's format differs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
