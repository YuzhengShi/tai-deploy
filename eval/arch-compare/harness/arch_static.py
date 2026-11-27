"""The static part of the architecture comparison: what each architecture is made of, counted from the code of the experiment's tree (tag thesis-2026-12 plus the overlay) and
from the persona files, with fixed rules (design 7.5 safety surface, 7.6 engineering, 10.6, 10.7). Nothing here runs a model. Writes `static.json` for arch_analyze.py (--static).

A file is counted WHOLE for an architecture when that architecture's code path imports or runs it (a rule fixed here, not a judgement per file: `wc -l` of the files in FILES[arch]).
The guard groups are those of eval/harness/guards.py (bash, read, competency, web, tool, leak; the suite is 86 checks at run time, 26 `note()` calls in the source, per-group counts
are not recorded anywhere, so a group is reported as applying or not, never as a number).

  python3 arch_static.py [--tree ~/tai-arch/tai] [--persona ~/tai-arch/persona] [--results results/arch-pilot.jsonl] [--stats results/stats-pilot.jsonl] [--out static.json]

The capacity model of arch_analyze.py reads three numbers from the file (design 7.4, 10.5): `container_mem_mib_median` (the median memory of an agent container: measured from the
`docker stats` samples of --stats when given, else the course host's own figure of eval/RESULTS.md, 167 MiB under pi), `host_mem_mib` and `warm_container_cap` (the COURSE host's, as
eval/RESULTS.md records them: 12 GB and at most 5 warm containers; this laptop's WSL is reported next to them, never used for the estimate).
"""
import glob
import json
import os
import re
import statistics
import sys

TREE = os.path.expanduser("~/tai-arch/tai")
PERSONA = os.path.expanduser("~/tai-arch/persona")

SRC = "container/agent-runner/src/"
RUNNER = [SRC + f for f in ("pi-runner.ts", "protocol.ts", "pi-support.ts", "prompt.ts", "session-log.ts", "api-errors.ts", "progress.ts", "arch.ts")]
PREFETCH = [SRC + "prefetch.ts", SRC + "tool-host.ts", SRC + "mcp-servers.ts"]
SERVER_CORE = [SRC + "ipc-mcp-stdio.ts", SRC + "disabled-tools.ts", SRC + "ipc-result.ts"]
CANVAS = ["container/scripts/canvas_api.py", "container/scripts/pacific_time.py", SRC + "access.ts", SRC + "brief-access.ts"]
BRIEF = [SRC + "weekly-brief.ts", "container/scripts/piazza_query.py"]
GITHUB = ["container/scripts/github_api.py", SRC + "github-access.ts"]
RUN_GO = [SRC + "run-go.ts"] + sorted(p for p in (os.path.join("src/sandbox", n) for n in os.listdir(os.path.join(TREE, "src/sandbox"))) if p.endswith(".ts") and ".test." not in p) if os.path.isdir(os.path.join(TREE, "src/sandbox")) else [SRC + "run-go.ts"]
KNOWLEDGE = ["leanrag/mcp_server.py", "leanrag/stub_query.py", "leanrag/query.py"]
LIMITS = [SRC + "tool-limits.ts", SRC + "task-limits.ts", SRC + "retry-guard.ts"]
GUARDS = [SRC + "guards.ts", SRC + "pi-guards.ts"]
OTHER_TOOLS = [SRC + f for f in ("show-document.ts", "chat-cards.ts", "course-docs.ts", "vision.ts", "image-text.ts", "web-fetch.ts")]

FILES = {
    "A0": RUNNER,
    "A1": RUNNER + PREFETCH + SERVER_CORE + CANVAS + BRIEF + ["leanrag/stub_query.py"],
    "A2": RUNNER + [SRC + "mcp-servers.ts"] + SERVER_CORE + CANVAS + BRIEF + GITHUB + RUN_GO + KNOWLEDGE + LIMITS + GUARDS,
    "A3": RUNNER + [SRC + "mcp-servers.ts", SRC + "tool-host.ts"] + SERVER_CORE + CANVAS + BRIEF + GITHUB + RUN_GO + KNOWLEDGE + LIMITS + GUARDS + OTHER_TOOLS,
}
TESTS = {   # the unit-test files whose subject an architecture uses (container/agent-runner/test/<name>.test.ts); the 86-check guard suite apart
    "A0": ["pi-support", "prompt", "session-log", "protocol-output", "api-errors", "arch"],
    "A1": ["pi-support", "prompt", "session-log", "protocol-output", "api-errors", "arch", "prefetch", "tool-host", "access", "brief-access", "weekly-brief", "mcp-credentials"],
    "A2": ["pi-support", "prompt", "session-log", "protocol-output", "api-errors", "arch", "access", "brief-access", "weekly-brief", "github-access", "run-go", "tool-limits", "task-limits",
           "retry-guard", "guards", "pi-guards", "mcp-credentials", "disabled-tools", "ipc-result"],
    "A3": None,   # all of them
}
GUARD_GROUPS = {"A0": ["leak (the host's outbound filter)"], "A1": ["leak (the host's outbound filter)"],
                "A2": ["tool", "leak"], "A3": ["bash", "read", "competency", "web", "tool", "leak"]}
CAPABILITIES = {   # what the MODEL can do, from the tool lists (arch.ts): fixed statements, checked against the captured requests by V3
    "A0": dict(shell=False, write_files=False, read_files=False, network=False, student_data="none (what the host's memory context holds)", credentials_beside_model_code="none: no credential is in the container's code path"),
    "A1": dict(shell=False, write_files=False, read_files=False, network=False, student_data="what the prefetch fetched (code chose it)", credentials_beside_model_code="in the runner's process (the prefetch's MCP client); the model has no tool to reach them"),
    "A2": dict(shell=False, write_files=False, read_files=False, network="through its five tools only (Canvas and GitHub of the stand-ins, the sandbox, the course search)", student_data="through canvas_query, github_query, weekly_brief (bound to the student by the server)", credentials_beside_model_code="in the MCP server's environment; no shell or file tool to read it (design 7.5, thesis 6-P7e)"),
    "A3": dict(shell=True, write_files=True, read_files=True, network="web_fetch (restricted for a student) and the shell", student_data="through every tool of the deployment", credentials_beside_model_code="the agent and the tool servers run as the same user in one container (thesis 6-P7e); the guards strip credentials from the shell's environment and refuse the paths that name them"),
}
ADD_ON_FEATURES = ("show_document", "show_chart", "show_trace", "ask_to_predict", "find_course_document", "schedule_task", "list_tasks", "send_message", "memory_query", "memory_store",
                   "start_mock_interview", "piazza_query", "render_diagram", "look_at_image", "read_image_text", "react_to_message")


def loc(path):
    try:
        with open(os.path.join(TREE, path), encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return None


def registered_tools():
    """The nanoclaw server's tool registrations, from the source (server.tool('name', ...))."""
    text = open(os.path.join(TREE, SRC + "ipc-mcp-stdio.ts"), encoding="utf-8").read()
    return re.findall(r"server\.tool\(\s*['\"]([a-z_]+)['\"]", text) + re.findall(r"^\s*['\"]([a-z_]+)['\"],\s*$", text, flags=re.M)


def main():
    global TREE, PERSONA
    args = sys.argv[1:]
    get = lambda flag, d=None: args[args.index(flag) + 1] if flag in args else d
    TREE = os.path.expanduser(get("--tree", TREE))
    PERSONA = os.path.expanduser(get("--persona", PERSONA))
    out = {"tree": TREE, "rule": "a file is counted whole for an architecture when its code path imports or runs it", "archs": {}}
    nano = sorted(set(registered_tools()))
    tests_all = sorted(os.path.basename(p)[:-8] for p in glob.glob(os.path.join(TREE, "container/agent-runner/test/*.test.ts")))
    request_stats = {}
    if get("--results"):
        by = {}
        for line in open(get("--results"), encoding="utf-8"):
            r = json.loads(line)
            if r.get("kind") == "env" or not r.get("turns"):
                continue
            for t in r["turns"]:
                for q in t.get("gateway_requests") or []:
                    if q.get("role") == "session":
                        by.setdefault(r["arch"], []).append(q)
        for arch, reqs in by.items():
            med = lambda k: statistics.median([q[k] for q in reqs if isinstance(q.get(k), int)] or [0])
            request_stats[arch] = {"requests": len(reqs), "system_bytes": med("system_bytes"), "tools_bytes": med("tools_bytes"), "messages_bytes": med("messages_bytes"),
                                   "n_tools_max": max([q.get("n_tools") or 0 for q in reqs] or [0])}
    for arch in ("A0", "A1", "A2", "A3"):
        files = sorted(set(FILES[arch]))
        counted = {f: loc(f) for f in files}
        persona_path = os.path.join(PERSONA, arch + ".md")
        persona_bytes = len(open(persona_path, "rb").read()) if os.path.exists(persona_path) else None
        tests = tests_all if TESTS[arch] is None else [t for t in TESTS[arch] if t in tests_all]
        a2_names = {"canvas_query", "github_query", "run_go", "weekly_brief"}
        out["archs"][arch] = {
            "files": counted, "loc_total": sum(v for v in counted.values() if v), "files_missing": [f for f, v in counted.items() if v is None],
            "persona_bytes": persona_bytes, "request": request_stats.get(arch), "tests": tests, "n_test_files": len(tests),
            "guard_groups_applying": GUARD_GROUPS[arch], "capabilities": CAPABILITIES[arch],
            "tools_exposed": {"A0": 0, "A1": 0, "A2": 5, "A3": None}[arch],
            "nanoclaw_tools_kept": {"A0": 0, "A1": 0, "A2": len(a2_names), "A3": len(nano)}[arch], "nanoclaw_tools_registered": len(nano),
            "processes_per_student": {"A0": "1 container (the runner)", "A1": "1 container (the runner) + the nanoclaw MCP server and a python search it starts for the prefetch",
                                      "A2": "1 container + the nanoclaw and leanrag MCP servers; a sandbox container on demand",
                                      "A3": "1 container + the nanoclaw and leanrag MCP servers; a sandbox container on demand; a shell"}[arch],
        }
    mem_samples = []
    if get("--stats"):
        for line in open(get("--stats"), encoding="utf-8"):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            m = re.match(r"([\d.]+)\s*([KMG]i?B)", str(row.get("mem") or ""))
            if m and str(row.get("name", "")).startswith("taiarch-"):
                mem_samples.append(float(m.group(1)) * {"KB": 1 / 1024, "KIB": 1 / 1024, "MB": 1.0, "MIB": 1.0, "GB": 1024.0, "GIB": 1024.0}[m.group(2).upper()])
    out["capacity"] = {
        "container_mem_mib_median": round(statistics.median(mem_samples), 1) if mem_samples else 167,
        "container_mem_source": ("%d docker stats samples of the agent containers in this experiment" % len(mem_samples)) if mem_samples else "eval/RESULTS.md: pi's median per container on the course host (167 MiB, max 196)",
        "host_mem_mib": 12288, "host_source": "the course host as eval/RESULTS.md:3 records it (8 CPUs, 12 GB); measure again on the day if the estimate is to be quoted",
        "warm_container_cap": 5, "cap_source": "eval/RESULTS.md:126-129: at most 5 warm containers, the 6th student waits for one to idle out",
    }
    try:
        out["capacity"]["this_machine_mem_mib"] = int([l for l in open("/proc/meminfo") if l.startswith("MemTotal")][0].split()[1]) // 1024
    except (OSError, IndexError, ValueError):
        pass
    out["capacity"].update({k: v for k, v in out["capacity"].items() if False})
    # the analysis reads these three at the top level too
    for k in ("container_mem_mib_median", "host_mem_mib", "warm_container_cap"):
        out[k] = out["capacity"][k]
    out["nanoclaw_tool_names"] = nano
    json.dump(out, open(get("--out", "static.json"), "w"), indent=1)
    print("%-4s %7s %8s %6s %s" % ("arch", "loc", "persona", "tests", "guard groups"))
    for arch, v in out["archs"].items():
        print("%-4s %7d %8s %6d %s" % (arch, v["loc_total"], v["persona_bytes"], v["n_test_files"], ", ".join(v["guard_groups_applying"])))
    print("nanoclaw tools registered in the source: %d" % len(nano))


if __name__ == "__main__":
    main()
